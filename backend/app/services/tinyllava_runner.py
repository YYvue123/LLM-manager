"""Validated configuration and durable enqueue/control operations."""
import json
import math
import zipfile
from pathlib import Path
from fastapi import HTTPException
from sqlalchemy import select, update, case
from sqlalchemy.exc import IntegrityError
from app.config import settings
from app.models import Task, TrainingRun, Dataset, BaseModel, ComputeNode
from app.services.rbac import get_user_data_scope, dataset_visible_under_data_scope
from app.services.tinyllava_data import inspect_zip

ACTIVE = ('pending', 'preparing', 'running', 'finalizing', 'stopping')
DEFAULTS = dict(learning_rate=2e-5, warmup_ratio=0.03, lr_scheduler_type='cosine',
    per_device_train_batch_size=1, gradient_accumulation_steps=4, num_train_epochs=3,
    max_seq_length=1024, train_split_ratio=1.0, weight_decay=0.01, use_lora=True,
    quantization_bits=0, lora_r=8, lora_alpha=16, lora_dropout=0.05, seed=42,
    bf16=True, fp16=False, eval_strategy='no', eval_steps=100, save_steps=100,
    save_total_limit=2, gradient_checkpointing=True, early_stopping_patience=0,
    early_stopping_metric='eval_loss', max_steps=-1)
FIXED = {k: DEFAULTS[k] for k in ('per_device_train_batch_size', 'max_seq_length',
    'train_split_ratio', 'use_lora', 'quantization_bits', 'lora_r', 'lora_alpha',
    'lora_dropout', 'bf16', 'fp16', 'eval_strategy', 'eval_steps',
    'gradient_checkpointing', 'early_stopping_patience', 'early_stopping_metric')}
BOUNDS = dict(learning_rate=(1e-6, 2e-4), warmup_ratio=(0, .2), weight_decay=(0, .1),
    gradient_accumulation_steps=(1,32), num_train_epochs=(1,20), seed=(0,2147483647),
    save_steps=(1,10000), save_total_limit=(1,3), max_steps=(-1,10000))

def validate_config(raw):
    if set(raw) - set(DEFAULTS):
        raise ValueError('Unsupported training parameters: ' + ', '.join(sorted(set(raw)-set(DEFAULTS))))
    cfg = {**DEFAULTS, **raw}
    for key, expected in FIXED.items():
        if type(cfg[key]) is not type(expected) and not (type(expected) is float and type(cfg[key]) is int):
            raise ValueError(f'Invalid type for {key}')
        if cfg[key] != expected:
            raise ValueError(f'TinyLLaVA P1 requires {key}={expected}')
    for key, (lo, hi) in BOUNDS.items():
        value = cfg[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not lo <= value <= hi:
            raise ValueError(f'{key} must be within [{lo}, {hi}]')
        if isinstance(DEFAULTS[key], int) and not isinstance(value, int):
            raise ValueError(f'{key} must be an integer')
    if cfg['max_steps'] == 0 or cfg['lr_scheduler_type'] not in ('cosine','linear','constant'):
        raise ValueError('Invalid max_steps or scheduler')
    return cfg

def supported_source(path):
    root = Path(settings.HXPROJECT_ROOT)
    native = root / 'TinyLLaVA-Qwen2-0.5B-SigLIP'
    converted = root / 'Tinyllava_vllm/vllm_models/tinyllava-qwen2-0.5b-llava-vllm'
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = root / 'Tinyllava_vllm' / candidate
    return candidate.resolve() in (native.resolve(), converted.resolve())

async def latest_run(db, task_id):
    return await db.scalar(select(TrainingRun).where(TrainingRun.task_id == task_id).order_by(TrainingRun.attempt.desc()).limit(1))

async def enqueue(db, data, current):
    if data.source_type != 'base' or data.gpu_count != 1 or data.val_dataset_id:
        raise HTTPException(400, 'P1 supports the validated 0.5B base model, one GPU, and no validation set')
    base = await db.get(BaseModel, data.source_id)
    ds = await db.get(Dataset, data.dataset_id)
    scope = await get_user_data_scope(db, current)
    if not base or (scope == 'own' and base.created_by not in (None, current.id)):
        raise HTTPException(404, 'Base model not found')
    if not ds or not dataset_visible_under_data_scope(ds.created_by, current.id, scope):
        raise HTTPException(404, 'Dataset not found')
    root = Path(settings.HXPROJECT_ROOT)
    native = root / 'TinyLLaVA-Qwen2-0.5B-SigLIP'
    converted = root / 'Tinyllava_vllm/vllm_models/tinyllava-qwen2-0.5b-llava-vllm'
    if not supported_source(base.source_path):
        raise HTTPException(400, 'This base model has not passed TinyLLaVA training validation')
    node = await db.get(ComputeNode, data.assigned_node_id) if data.assigned_node_id else await db.scalar(
        select(ComputeNode).where(ComputeNode.host == settings.TRAINING_NODE_HOST, ComputeNode.status == 'online').limit(1))
    if not node or node.host != settings.TRAINING_NODE_HOST or node.status != 'online':
        raise HTTPException(400, 'Select the local Ubuntu training node')
    indexes = data.assigned_gpu_indexes or []
    if len(indexes) > 1 or any(type(i) is not int or i < 0 or i >= node.device_count for i in indexes):
        raise HTTPException(400, 'Select one valid GPU')
    try:
        cfg = validate_config(data.training_config or {})
        archive = Path(ds.file_path).resolve()
        if archive.suffix.lower() != '.zip' or not archive.is_relative_to(Path(settings.TRAINING_DATA_ROOT).resolve()):
            raise ValueError('Upload a multimodal ZIP dataset before creating a real training task')
        inspect_zip(archive)
    except (ValueError, OSError, zipfile.BadZipFile, KeyError) as exc:
        raise HTTPException(400, str(exc)) from exc
    snapshot = dict(source=str(native), processor=str(converted/'processor_config.json'),
        dataset=str(archive), dataset_id=ds.id, dataset_version=ds.version, training=cfg,
        requested_gpu=indexes[0] if indexes else None)
    task = Task(name=data.name, base_model_id=base.id, source_name=base.name,
        dataset_id=ds.id, experiment_id=data.experiment_id, gpu_count=1, created_by=current.id,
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


async def retry(db, task, run):
    if run.status not in ('failed','cancelled'):
        raise HTTPException(400, 'Only failed/cancelled attempts can be retried')
    new = TrainingRun(task_id=task.id, attempt=run.attempt+1, config_json=run.config_json,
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
