"""Validated configuration and durable enqueue/control operations."""
import json
import socket
import zipfile
from pathlib import Path
from fastapi import HTTPException
from sqlalchemy import select, update, case
from sqlalchemy.exc import IntegrityError
from app.config import settings
from app.models import Task, TrainingRun, Dataset, BaseModel, ComputeNode, FinetunedModel
from app.services.rbac import get_user_data_scope, dataset_visible_under_data_scope
from app.services.tinyllava_data import inspect_dataset

ACTIVE = ('pending', 'preparing', 'running', 'finalizing', 'stopping')
from app.services.tinyllava_parameters import DEFAULTS, validate_config

from app.services.tinyllava_factory import ascend_interpreter
from app.services.tinyllava_sources import resolve_source, supported_source

async def latest_run(db, task_id):
    return await db.scalar(select(TrainingRun).where(TrainingRun.task_id == task_id).order_by(TrainingRun.attempt.desc()).limit(1))

async def enqueue(db, data, current):
    if data.source_type not in ('base','finetuned') or data.gpu_count not in (1,2):
        raise HTTPException(400, 'Select a supported base checkpoint, one or two GPUs, with compatible architecture')
    base = await db.get(BaseModel if data.source_type=='base' else FinetunedModel, data.source_id)
    ds = await db.get(Dataset, data.dataset_id)
    scope = await get_user_data_scope(db, current)
    if not base or (scope == 'own' and base.created_by not in (None, current.id)):
        raise HTTPException(404, 'Base model not found')
    if not ds or not dataset_visible_under_data_scope(ds.created_by, current.id, scope):
        raise HTTPException(404, 'Dataset not found')
    try:
        model_spec = resolve_source(base.source_path if data.source_type=='base' else base.path)
    except (ValueError, OSError, KeyError) as exc:
        raise HTTPException(400, str(exc)) from exc
    from app.services.device_info import get_ascend_info, is_local_compute_host

    vendor = 'ascend' if base.hardware_type == 'ascend' else 'nvidia'
    node = await db.get(ComputeNode, data.assigned_node_id) if data.assigned_node_id else await db.scalar(
        select(ComputeNode).where(ComputeNode.vendor == vendor, ComputeNode.status == 'online',
            ComputeNode.host.in_([settings.TRAINING_NODE_HOST, socket.gethostname(), '', 'localhost', '127.0.0.1', '::1']))
        .order_by(case((ComputeNode.host == settings.TRAINING_NODE_HOST, 0), else_=1), ComputeNode.id).limit(1))
    if not node or not is_local_compute_host(node.host) or node.status != 'online' or node.vendor != vendor:
        raise HTTPException(400, '请选择与模型硬件类型匹配的本机在线训练节点')
    if vendor == 'ascend' and not ascend_interpreter():
        raise HTTPException(503, '请先配置昇腾训练 Python 环境')
    indexes = list(data.assigned_gpu_indexes or [])
    if (indexes and len(indexes) != data.gpu_count) or len(set(indexes)) != len(indexes) or any(type(i) is not int or i < 0 or i >= node.device_count for i in indexes):
        raise HTTPException(400, 'Select the requested number of distinct valid GPUs')
    if not indexes:
        from app.api.compute_nodes import _collect_node_usage, _summary_from_usage
        from app.services.gpu_occupancy import resolve_gpu_indexes
        usage = await _collect_node_usage(db, [node.id])
        used = set(_summary_from_usage(node.device_count or 0, usage.get(node.id, {})).get("gpu_used_indexes") or [])
        indexes = resolve_gpu_indexes([], count=data.gpu_count, device_count=node.device_count or 0, used=used)
        if len(indexes) != data.gpu_count:
            raise HTTPException(400, 'Not enough free GPUs on the training node')
    ascend_devices = None
    if vendor == 'ascend':
        info = await get_ascend_info(allow_mock=False)
        cards = {card['index']: card for card in info['gpus']}
        if not info['available']:
            raise HTTPException(503, info.get('error') or '无法读取本机昇腾设备')
        if any(index not in cards for index in indexes):
            raise HTTPException(400, '选中的昇腾卡位已变化，请同步真实节点后重试')
        ascend_devices = {str(index): cards[index]['runtime_index'] for index in indexes}
    try:
        cfg = validate_config(data.training_config or {})
        if vendor == 'ascend' and cfg['training_recipe'] == 'qlora_int8':
            raise ValueError('昇腾训练支持 BF16，当前 int8 QLoRA 配方依赖 NVIDIA')
        if cfg['training_recipe']=='qlora_int8' and data.gpu_count!=1:
            raise ValueError('QLoRA int8 currently supports one GPU per task')
        archive = Path(ds.file_path).resolve()
        if not any(archive.is_relative_to(Path(root).resolve()) for root in (settings.TRAINING_DATA_ROOT, settings.UPLOAD_DIR)):
            raise ValueError('Dataset path is outside managed upload directories')
        samples = inspect_dataset(archive)
        if cfg['tune_type_llm']=='frozen' and not any(row.get('image') for row in samples):
            raise ValueError('Connector-only training requires image samples')
        validation = None
        if data.val_dataset_id:
            val = await db.get(Dataset, data.val_dataset_id)
            if not val or not dataset_visible_under_data_scope(val.created_by, current.id, scope):
                raise HTTPException(404, 'Validation dataset not found')
            if val.id == ds.id:
                raise ValueError('Training and validation datasets must differ')
            validation = Path(val.file_path).resolve()
            if not any(validation.is_relative_to(Path(r).resolve()) for r in (settings.TRAINING_DATA_ROOT, settings.UPLOAD_DIR)):
                raise ValueError('Validation path is outside managed uploads')
            inspect_dataset(validation)
        if cfg['evaluation_strategy'] != 'no' and validation is None:
            raise ValueError('Select a validation dataset to enable evaluation')
        if validation is not None and cfg['evaluation_strategy'] == 'no':
            raise ValueError('Select steps or epoch evaluation for the validation dataset')
    except (ValueError, OSError, zipfile.BadZipFile, KeyError) as exc:
        raise HTTPException(400, str(exc)) from exc
    snapshot = dict(**model_spec, vendor=vendor,
        dataset=str(archive), dataset_id=ds.id, dataset_version=ds.version, training=cfg, validation=str(validation) if validation else None,
        val_dataset_id=data.val_dataset_id,
        requested_gpu=indexes[0] if indexes else None, requested_gpus=indexes, gpu_count=data.gpu_count)
    if ascend_devices is not None:
        snapshot['ascend_devices'] = ascend_devices
    task = Task(name=data.name, base_model_id=base.id if data.source_type=='base' else base.parent_base_id,
        parent_model_id=base.id if data.source_type=='finetuned' else None, source_name=base.name,
        dataset_id=ds.id, val_dataset_id=data.val_dataset_id, experiment_id=data.experiment_id, gpu_count=data.gpu_count, created_by=current.id,
        status='pending', training_config=json.dumps(cfg), assigned_node_id=node.id,
        assigned_gpu_indexes=json.dumps(indexes), logs='Queued for TinyLLaVA worker.\n')
    db.add(task)
    await db.flush()
    run = TrainingRun(task_id=task.id, attempt=1, config_json=json.dumps(snapshot))
    db.add(run)
    await db.flush()
    run.output_path = str(Path(settings.TRAINING_RUNS_ROOT)/str(task.id)/str(run.attempt))
    return task

async def request_stop(db, task, run):
    result = await db.execute(update(TrainingRun).where(
        TrainingRun.id == run.id, TrainingRun.status.in_(ACTIVE)).values(
        cancel_requested=True,
        status=case((TrainingRun.status == 'pending', 'cancelled'), else_=TrainingRun.status)))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(400, 'Run is not active')
    await db.refresh(run)
    task.status = 'cancelled' if run.status == 'cancelled' else 'stopping'
    await db.commit()


async def retry(db, task, run, snapshot=None):
    if run.status not in ('failed','cancelled'):
        raise HTTPException(400, 'Only failed/cancelled attempts can be retried')
    new = TrainingRun(task_id=task.id, attempt=run.attempt+1, config_json=json.dumps(snapshot) if snapshot is not None else run.config_json,
        output_path=str(Path(settings.TRAINING_RUNS_ROOT)/str(task.id)/str(run.attempt+1)))
    db.add(new)
    task.status='pending'; task.progress=0; task.logs='Queued new attempt.\n'
    task.loss_history='[]'; task.mlflow_metrics='{}'; task.error_message=''
    task.checkpoint_steps='[]'; task.training_started_at=None; task.training_duration_seconds=None
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, 'Another request already created the next attempt') from exc


def resumable_checkpoints(run):
    if run.status not in ('failed','cancelled'): return []
    result=[]
    for path in (Path(run.output_path)/'output/adapter').glob('checkpoint-*'):
        required=('trainer_state.json','optimizer.pt','scheduler.pt','platform_checkpoint.json','trainable_non_lora.bin')
        if not all((path/name).is_file() for name in required): continue
        if not list(path.glob('rng_state*.pth')): continue
        if not ((path/'adapter_model.safetensors').is_file() or (path/'model.safetensors').is_file() or (path/'model.safetensors.index.json').is_file()): continue
        try:
            step=int(path.name.rsplit('-',1)[1])
            if json.loads((path/'trainer_state.json').read_text())['global_step']!=step: continue
            result.append(step)
        except (ValueError,KeyError,OSError): continue
    return sorted(result)

async def resume(db,task,run,step):
    if step not in resumable_checkpoints(run):
        raise HTTPException(400,'A complete checkpoint from a failed/cancelled attempt is required')
    checkpoint=Path(run.output_path)/'output/adapter'/f'checkpoint-{step}'
    spec=json.loads((Path(run.output_path)/'config.json').read_text())
    if spec['training']['max_steps']>0 and step>=spec['training']['max_steps']:
        raise HTTPException(400,'Checkpoint already reached configured max_steps')
    spec['resume_from_checkpoint']=str(checkpoint)
    spec['resume_dataset_sha256']=spec['dataset_sha256']
    spec['dataset']=str(Path(run.output_path)/('dataset'+Path(spec['dataset']).suffix.lower()))
    if spec.get('validation'):
        spec['validation']=str(Path(run.output_path)/('validation'+Path(spec['validation']).suffix.lower()))
    await retry(db,task,run,snapshot=spec)
