"""Durable conversion/verification attempts and transactional model registration."""
import asyncio
from datetime import datetime
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import time
import traceback
from fastapi import HTTPException
from sqlalchemy import select, update, case
from sqlalchemy.exc import IntegrityError
from app.config import settings
from app.database import async_session
from app.models import TrainingRun, TrainingExport, Task, FinetunedModel

REPO = Path(__file__).resolve().parents[3]
ACTIVE = ('pending', 'converting', 'preparing', 'verifying')

async def latest_export(db, run_id):
    return await db.scalar(select(TrainingExport).where(TrainingExport.run_id==run_id)
                           .order_by(TrainingExport.attempt.desc()).limit(1))

async def enqueue_export(db, run):
    if run.status != 'completed':
        raise HTTPException(400, 'Training must complete before exporting')
    previous = await latest_export(db,run.id)
    if previous and previous.status in (*ACTIVE,'completed'):
        return previous
    attempt = previous.attempt+1 if previous else 1
    export=TrainingExport(run_id=run.id,attempt=attempt,
        output_path=str(Path(run.output_path)/'exports'/str(attempt)),gpu_index=run.gpu_index)
    db.add(export)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409,'Another request already queued the next export') from exc
    return export

async def cancel_export(db, export):
    result=await db.execute(update(TrainingExport).where(TrainingExport.id==export.id,
        TrainingExport.status.in_(ACTIVE)).values(cancel_requested=True,
        status=case((TrainingExport.status=='pending','cancelled'),else_=TrainingExport.status)))
    if result.rowcount != 1:
        raise HTTPException(400,'Export is not active')
    await db.commit()

def deploy_manifest(export, run, spec):
    uid=f'tinyllava-qwen2-task-{run.task_id}-run-{run.id}'
    folder=Path(export.output_path)
    register=json.loads((Path(settings.HXPROJECT_ROOT)/
        'Tinyllava_vllm/xinference_models/tinyllava-qwen2-0.5b-vllm.json').read_text())
    native_report=json.loads((Path(run.output_path)/'output/report.json').read_text())
    model_size=str(round(native_report.get('language_parameters', 500000000)/1e9,1)).replace('.', '_')
    context=spec['training'].get('model_max_length',1024)
    register['model_specs'][0]['model_size_in_billions']=model_size
    register['model_name']=uid
    register['context_length']=context
    register['model_description']=f'TinyLLaVA trained task {run.task_id}, run {run.id}'
    # Match the validated qwen2_base template, including its initial instruction.
    register['chat_template'] = (
        "A chat between a curious user and an artificial intelligence assistant. "
        "The assistant gives helpful, detailed, and polite answers to the user's questions. "
        "{% for message in messages %}{% if message['role'] == 'user' %}USER: "
        "{% if message['content'] is string %}{{ message['content'] }}{% else %}"
        "{% for content in message['content'] %}{% if content['type'] in ['image', 'image_url'] %}<image>\n"
        "{% endif %}{% endfor %}{% for content in message['content'] %}"
        "{% if content['type'] == 'text' %}{{ content['text'] }}{% endif %}{% endfor %}{% endif %} ASSISTANT: "
        "{% elif message['role'] == 'assistant' %}{{ message['content'] }}{% endif %}{% endfor %}")
    (folder/'register.json').write_text(json.dumps(register,indent=2))
    ascend = spec.get('vendor') == 'ascend'
    serving = folder / ('serving-ascend' if ascend else 'serving')
    deploy=dict(source='local',alias=uid,model_name=uid,model_uid=uid,
        model_path=str(serving),register_file=str(folder/'register.json'),
        gpu_idx=export.gpu_index or 0,size_in_billions=model_size,model_format='pytorch',
        quantization='none',context_length=context,gpu_memory_utilization=.7,
        limit_mm_per_prompt={'image':1},enforce_eager=True,trust_remote_code=False,
        generation={'temperature':0.0,'top_p':1.0,'max_tokens':256})
    if ascend:
        deploy['vllm_args'] = {
            'max_num_seqs': 8,
            'max_num_batched_tokens': max(2048, int(context or 2048)),
        }
    manifest=dict(status='verified',run_id=run.id,export_id=export.id,
        native_path=str(Path(run.output_path)/'output/merged'),deploy_config=deploy,
        dataset_sha256=spec['dataset_sha256'])
    (folder/'artifact.json').write_text(json.dumps(manifest,indent=2))
    # The pre-existing inference daemon may not have the service group's new
    # membership. Grant only traversal to ancestors and read access to serving files.
    user = settings.TRAINING_SERVING_USER
    if user:
        root = Path(settings.TRAINING_RUNS_ROOT).resolve()
        folder.resolve().relative_to(root)
        for parent in (folder, *folder.parents):
            subprocess.run(['/usr/bin/setfacl', '-m', f'u:{user}:x', str(parent)], check=True)
            if parent == root:
                break
        for target in dict.fromkeys([folder / 'serving', serving]):
            subprocess.run(['/usr/bin/setfacl', '-R', '-m', f'u:{user}:rX', str(target)], check=True)
        subprocess.run(['/usr/bin/setfacl', '-m', f'u:{user}:r', str(folder/'register.json')], check=True)
    return deploy

async def register_model(db, export, run, deploy):
    # The worker is single-owner; model + export + task commit as one transaction.
    if export.model_id:
        return export.model_id
    task=await db.get(Task,run.task_id)
    folder=Path(export.output_path)
    size=sum(p.stat().st_size for p in (folder/'serving').rglob('*.safetensors'))/1024**3
    if size <= 0:
        raise RuntimeError('Serving weights are missing')
    model=FinetunedModel(name=task.name,version=f'v1.{run.attempt}',created_by=task.created_by,
        parent_base_id=task.base_model_id,parent_model_id=task.parent_model_id,
        root_base_name=task.source_name,task_id=task.id,path=str(Path(run.output_path)/'output/merged'),
        size_gb=size,training_config=task.training_config,mlflow_metrics=task.mlflow_metrics,
        lineage=f'base:{task.base_model_id}/task:{task.id}/run:{run.id}/export:{export.id}',
        serving_name=deploy['model_uid'],deploy_config_json=json.dumps(deploy),vram_gb=9,
        hardware_type=json.loads(run.config_json).get('vendor', 'nvidia'),
        capability_tags='["qa", "text_generation"]')
    db.add(model); await db.flush()
    export.model_id=model.id; export.status='completed'; export.heartbeat=datetime.utcnow()
    task.created_model_id=model.id
    if task.created_by:
        from app.models import Notification
        db.add(Notification(
            user_id=task.created_by,
            title='训练产物已导出',
            message=f'{task.name} 已注册为模型 #{model.id}，可在微调模型中部署',
            type='success',
        ))
    await db.commit()
    return model.id

async def terminate(proc):
    try: os.killpg(proc.pid,signal.SIGTERM)
    except ProcessLookupError: return
    deadline=time.monotonic()+15
    while proc.poll() is None and time.monotonic()<deadline:
        await asyncio.sleep(.25)
    try: os.killpg(proc.pid,signal.SIGKILL)
    except ProcessLookupError: pass
    proc.wait(timeout=10)

async def execute_export(export_id,gpu,should_stop):
    proc=None; stage='converting'
    try:
        async with async_session() as db:
            claimed=await db.execute(update(TrainingExport).where(TrainingExport.id==export_id,
                TrainingExport.status=='pending',TrainingExport.cancel_requested==False)
                .values(status='converting',gpu_index=gpu,heartbeat=datetime.utcnow()))
            if claimed.rowcount!=1:
                await db.rollback(); return
            export=await db.get(TrainingExport,export_id)
            run=await db.get(TrainingRun,export.run_id)
            if run.status!='completed': raise RuntimeError('Training is not complete')
            folder=Path(export.output_path); run_folder=Path(run.output_path)
            await db.commit()
        folder.mkdir(parents=True,exist_ok=False)
        native=run_folder/'output/merged'
        weight_bytes=sum(p.stat().st_size for p in native.rglob('*.safetensors'))
        if shutil.disk_usage(folder).free < weight_bytes*2 + 1024**3:
            raise RuntimeError('Insufficient data-disk space for serving export')
        report=run_folder/'output/report.json'
        spec=json.loads((run_folder/'config.json').read_text())
        if not json.loads(report.read_text()).get('native_reload_matches'):
            raise RuntimeError('Native artifact verification has not passed')
        from app.services.tinyllava_data import normalize_unpacked_dataset
        image=normalize_unpacked_dataset(run_folder/'dataset')[0].get('image')
        ascend = spec.get('vendor') == 'ascend'
        runtime_gpu = gpu
        if ascend:
            from app.services.training_gpu import ascend_runtime_indexes

            from app.services.real_model_env import serving_python
            python = Path(serving_python('ascend'))
            if not python.is_file():
                raise RuntimeError(f'未找到昇腾推理 Python：{python}')
            runtime_gpu = (await asyncio.to_thread(ascend_runtime_indexes, [gpu], spec.get('ascend_devices')))[0]
        else:
            python = Path(settings.HXPROJECT_ROOT)/'Tinyllava_vllm/.venv/bin/python'
        env=dict(os.environ)
        if ascend:
            from app.services.real_model_env import load_ascend_env
            env.update(load_ascend_env())
        cache=folder/'cache'; cache.mkdir()
        for key in ('TMPDIR','HF_HOME','FLASHINFER_WORKSPACE_BASE','VLLM_CACHE_ROOT','TORCHINDUCTOR_CACHE_DIR','XDG_CACHE_HOME'):
            path=cache/key.lower(); path.mkdir(); env[key]=str(path)
        env.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PYTHONUNBUFFERED='1',
            PATH=str(python.parent)+os.pathsep+env.get('PATH',''))
        env['ASCEND_RT_VISIBLE_DEVICES' if ascend else 'CUDA_VISIBLE_DEVICES'] = str(runtime_gpu)
        verify_serving = folder / ('serving-ascend' if ascend else 'serving')
        commands=[('converting',[str(python),str(REPO/'training/tinyllava/export_vllm.py'),
            '--source',str(native),'--output',str(folder/'serving')])]
        if ascend:
            commands.append(('preparing',[str(python),str(Path(settings.HXPROJECT_ROOT)/'Tinyllava_vllm/scripts/prepare_ascend_models.py'),
                '--source',str(folder/'serving'),'--output',str(verify_serving)]))
        commands.append(('verifying',[str(python),str(REPO/'training/tinyllava/verify_export.py'),
            '--native-report',str(report),'--serving',str(verify_serving),
            *(['--image',str(run_folder/'dataset'/image)] if image else []),
            '--report',str(folder/'verification.json'),'--gpu',str(runtime_gpu),
            *(['--vendor', 'ascend'] if ascend else [])]))
        with (folder/'stdout.log').open('wb') as log:
            for stage,command in commands:
                async with async_session() as db:
                    export=await db.get(TrainingExport,export_id)
                    if export.cancel_requested or should_stop(): raise RuntimeError('Export interrupted')
                    export.status=stage; await db.commit()
                proc=subprocess.Popen(command,cwd=REPO,env=env,stdout=log,stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,start_new_session=True)
                async with async_session() as db:
                    export=await db.get(TrainingExport,export_id); export.pid=proc.pid
                    export.process_started=Path(f'/proc/{proc.pid}/stat').read_text().split(') ')[1].split()[19]
                    await db.commit()
                while proc.poll() is None:
                    async with async_session() as db:
                        export=await db.get(TrainingExport,export_id)
                        cancelled=export.cancel_requested
                        export.heartbeat=datetime.utcnow(); await db.commit()
                    if cancelled or should_stop():
                        await terminate(proc); raise RuntimeError('Export interrupted')
                    await asyncio.sleep(2)
                if proc.returncode!=0: raise RuntimeError(f'{stage} exited with code {proc.returncode}; inspect export logs')
                proc=None
        stage='registration'
        verification=json.loads((folder/'verification.json').read_text())
        if verification.get('status')!='passed' or not verification.get('matches'):
            raise RuntimeError('Native/vLLM comparison failed')
        async with async_session() as db:
            export=await db.get(TrainingExport,export_id); run=await db.get(TrainingRun,export.run_id)
            # Conditional write obtains the SQLite write lock before registration,
            # so a simultaneous cancellation cannot leave a cancelled model published.
            claimed=await db.execute(update(TrainingExport).where(TrainingExport.id==export.id,
                TrainingExport.cancel_requested==False).values(heartbeat=datetime.utcnow()))
            if claimed.rowcount!=1 or should_stop(): raise RuntimeError('Export interrupted before registration')
            deploy=deploy_manifest(export,run,spec)
            await register_model(db,export,run,deploy)
    except Exception as exc:
        if proc is not None: await terminate(proc)
        traceback.print_exc()
        async with async_session() as db:
            export=await db.get(TrainingExport,export_id)
            export.status='cancelled' if export.cancel_requested else 'failed'
            export.error_message=str(exc)[-2000:]; export.failure_stage=stage
            export.heartbeat=datetime.utcnow(); await db.commit()

async def recover_exports(db):
    stale=(await db.scalars(select(TrainingExport).where(TrainingExport.status.in_(('converting','preparing','verifying'))))).all()
    for export in stale:
        path=Path(f'/proc/{export.pid}/stat') if export.pid else None
        if path and path.exists() and path.read_text().split(') ')[1].split()[19]==export.process_started:
            raise RuntimeError('Export child remains alive; require systemd cgroup cleanup')
        export.status='failed'; export.failure_stage='worker_restart'
        export.error_message='Worker restarted; retry export without retraining'
    await db.commit()
