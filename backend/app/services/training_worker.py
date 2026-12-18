"""One durable worker per local server. Run under systemd KillMode=control-group."""
import asyncio
from contextlib import ExitStack
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time
import traceback
from sqlalchemy import select, update
from app.config import settings
from app.database import async_session, init_db
from app.models import Task, TrainingRun, TrainingExport, Notification
from app.services.training_artifacts import enqueue_export, execute_export, recover_exports
from app.services import tinyllava_data
from app.services.tinyllava_factory import ascend_interpreter, factory_root, launch
from app.services.training_gpu import ascend_runtime_indexes, gpu_lease, free_gpus

REPO = Path(__file__).resolve().parents[3]
STOP = False
CHILD = None

def stopping(*_):
    global STOP
    STOP = True

def list_checkpoint_steps(output: Path):
    return sorted(int(p.name.split('-')[-1])
                  for p in (output / 'adapter').glob('checkpoint-*')
                  if p.name.split('-')[-1].isdigit())

async def kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + 15
    while proc.poll() is None and time.monotonic() < deadline:
        await asyncio.sleep(.25)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait(timeout=10)

async def finish(run_id, status, error='', code=None):
    async with async_session() as db:
        run = await db.get(TrainingRun, run_id)
        task = await db.get(Task, run.task_id)
        # A cancellation arriving just as the child exits must still win.
        if run.cancel_requested:
            status = 'cancelled'
        run.status = task.status = status
        run.exit_code = code
        run.heartbeat = datetime.utcnow()
        task.error_message = error[-500:]
        if task.training_started_at:
            task.training_duration_seconds = (datetime.utcnow()-task.training_started_at).total_seconds()
        output = Path(run.output_path) / 'output'
        if output.exists():
            task.checkpoint_steps = json.dumps(list_checkpoint_steps(output))
        if status == 'completed':
            task.progress = 100
            await enqueue_export(db, run)
        if status in ('completed', 'failed') and task.created_by:
            title = '训练任务完成' if status == 'completed' else '训练任务失败'
            message = task.name if status == 'completed' else f'{task.name}\n原因: {error[-500:]}'
            db.add(Notification(
                user_id=task.created_by,
                title=title,
                message=message,
                type='success' if status == 'completed' else 'error',
            ))
        await db.commit()

async def refresh(run_id, output, log, offset, history):
    metrics = {}
    finalizing = False
    events = output/'events.jsonl'
    if events.exists():
        with events.open() as stream:
            stream.seek(offset)
            for _ in range(1000):
                start = stream.tell()
                line = stream.readline()
                if not line or not line.endswith('\n'):
                    stream.seek(start)
                    break
                event = json.loads(line)
                if 'loss' in event:
                    history.append(event['loss'])
                if event.get('stage') == 'finalizing':
                    finalizing = True
                if 'step' in event:
                    metrics = event
            offset = stream.tell()
    async with async_session() as db:
        run = await db.get(TrainingRun, run_id)
        task = await db.get(Task, run.task_id)
        run.heartbeat = datetime.utcnow()
        task.loss_history = json.dumps(history[-10000:])
        if finalizing and not run.cancel_requested:
            run.status = task.status = 'finalizing'
        if metrics and 'step' in metrics:
            previous=json.loads(task.mlflow_metrics or '{}')
            task.mlflow_metrics = json.dumps({**previous,**metrics})
            if metrics.get('best_checkpoint_step') is not None:
                task.best_checkpoint_step=metrics['best_checkpoint_step']
            task.progress = min(99, 100 * metrics.get('step',0)/max(1,metrics.get('total_steps',1)))
        if log.exists():
            with log.open('rb') as stream:
                stream.seek(max(0,log.stat().st_size-65536))
                task.logs = stream.read().decode('utf-8',errors='replace')
        task.checkpoint_steps = json.dumps(list_checkpoint_steps(output))
        cancel = run.cancel_requested
        await db.commit()
    return offset, cancel

async def execute(run_id, gpus):
    gpu=gpus[0]
    global CHILD
    stage = 'preparing'
    proc = None
    try:
        async with async_session() as db:
            run = await db.get(TrainingRun, run_id)
            if run.status != 'pending' or run.cancel_requested:
                return
            claimed = await db.execute(update(TrainingRun).where(
                TrainingRun.id == run_id, TrainingRun.status == 'pending',
                TrainingRun.cancel_requested == False).values(status='preparing'))
            if claimed.rowcount != 1:
                await db.rollback()
                return
            task = await db.get(Task, run.task_id)
            task.status = 'preparing'
            run.gpu_index = gpu
            run.heartbeat = datetime.utcnow()
            task.assigned_gpu_indexes = json.dumps(gpus)
            task.training_started_at = datetime.utcnow()
            spec = json.loads(run.config_json)
            from app.services.tinyllava_parameters import upgrade_legacy
            spec['training'] = upgrade_legacy(spec['training'])
            folder = Path(run.output_path)
            await db.commit()
        # A restart cannot overwrite any previous attempt's output.
        folder.mkdir(parents=True, exist_ok=False)
        source_bytes = sum(p.stat().st_size for p in Path(spec['source']).rglob('*') if p.is_file())
        if shutil.disk_usage(folder).free < source_bytes * 8 + 4 * 1024**3:
            raise RuntimeError('Insufficient space for checkpoints and merged artifacts')
        archive = folder/('dataset' + Path(spec['dataset']).suffix.lower())
        await asyncio.to_thread(shutil.copyfile, spec['dataset'], archive)
        digest = hashlib.sha256()
        with archive.open('rb') as stream:
            for block in iter(lambda: stream.read(1024*1024), b''):
                digest.update(block)
        if spec.get('resume_dataset_sha256') and digest.hexdigest()!=spec['resume_dataset_sha256']:
            raise ValueError('Resume dataset snapshot hash changed')
        import importlib
        data_mod = importlib.reload(tinyllava_data)
        await asyncio.to_thread(data_mod.inspect_dataset, archive, folder/'dataset')
        if spec.get('validation'):
            val_archive=folder/('validation'+Path(spec['validation']).suffix.lower())
            await asyncio.to_thread(shutil.copyfile,spec['validation'],val_archive)
            await asyncio.to_thread(data_mod.inspect_dataset,val_archive,folder/'validation')
            spec['validation_dir']=str(folder/'validation')
            spec['validation_sha256']=hashlib.sha256(val_archive.read_bytes()).hexdigest()
        spec.update(dataset_sha256=digest.hexdigest(), dataset_dir=str(folder/'dataset'),
                    output=str(folder/'output'), gpu=gpu, gpus=gpus, run_id=run_id)
        ascend = spec.get('vendor') == 'ascend'
        if ascend:
            spec['runtime_gpus'] = await asyncio.to_thread(ascend_runtime_indexes, gpus, spec.get('ascend_devices'))
        root = factory_root()
        api = launch().detect_factory_api(root)
        python = ascend_interpreter() if ascend else settings.TINYLLAVA_TRAIN_PYTHON
        if ascend and not python:
            raise RuntimeError('请先配置昇腾训练 Python 环境')
        installation = json.loads((REPO/'training/tinyllava/installation.json').read_text())
        (folder/'manifest.json').write_text(json.dumps({'configuration':spec,'installation':installation,'factory_api':api,'factory_root':str(root)},indent=2))
        config_path = folder/'config.json'
        config_path.write_text(json.dumps(spec,indent=2))
        command = launch().training_command(
            api=api, python=python, repo=REPO, config_path=config_path, nproc=len(gpus))
        env = dict(os.environ)
        env.update(launch().pythonpath_update(api, root, env.get('PYTHONPATH', '')))
        if api == 'workflow':
            env['TINYLLAVA_FACTORY_ROOT'] = str(root)
        cache = folder/'cache'; cache.mkdir()
        for key in ('TMPDIR','HF_HOME','TORCH_EXTENSIONS_DIR','XDG_CACHE_HOME'):
            target=cache/key.lower(); target.mkdir(); env[key]=str(target)
        if ascend:
            env['ASCEND_RT_VISIBLE_DEVICES'] = ','.join(map(str, spec['runtime_gpus']))
        else:
            env.update(CUDA_VISIBLE_DEVICES=','.join(map(str,gpus)), NCCL_P2P_DISABLE='1', NCCL_IB_DISABLE='1')
        env.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', PYTHONUNBUFFERED='1', WANDB_DISABLED='true')
        stage = 'training'
        log = folder/'stdout.log'
        async with async_session() as db:
            run=await db.get(TrainingRun,run_id)
            if run.cancel_requested or STOP:
                await finish(run_id,'cancelled')
                return
        with log.open('wb') as stream:
            proc = subprocess.Popen(command, cwd=REPO, env=env, stdout=stream,
                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
            CHILD = proc
            async with async_session() as db:
                run=await db.get(TrainingRun,run_id); task=await db.get(Task,run.task_id)
                run.pid=proc.pid
                run.process_started=Path(f'/proc/{proc.pid}/stat').read_text().split(') ')[1].split()[19]
                run.status=task.status='running'
                task.script_command=__import__('shlex').join(command)
                await db.commit()
            offset=0; history=[]
            while proc.poll() is None:
                offset,cancel=await refresh(run_id,folder/'output',log,offset,history)
                if cancel or STOP:
                    await kill_group(proc)
                    break
                await asyncio.sleep(2)
            await refresh(run_id,folder/'output',log,offset,history)
        if STOP:
            raise RuntimeError('Worker interrupted; retry creates a new attempt')
        if proc.returncode != 0:
            raise RuntimeError(f'Training exited with code {proc.returncode}; see task log')
        stage='artifact_validation'
        report=json.loads((folder/'output/report.json').read_text())
        if report.get('status') != 'passed' or not report.get('native_reload_matches'):
            raise RuntimeError('Native artifact verification failed')
        await finish(run_id,'completed',code=0)
    except Exception as exc:
        if proc is not None:
            await kill_group(proc)
        traceback.print_exc()
        async with async_session() as db:
            run=await db.get(TrainingRun,run_id)
            run.failure_stage=stage
            await db.commit()
        await finish(run_id,'failed',str(exc),proc.returncode if proc else None)
    finally:
        CHILD=None

async def main():
    import fcntl
    root=Path(settings.TRAINING_RUNS_ROOT); root.mkdir(parents=True,exist_ok=True)
    with (root/'worker.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        await init_db()
        # systemd kills the whole service cgroup before restart. For manual runs,
        # refuse recovery if a recorded process with the same identity is alive.
        async with async_session() as db:
            stale=(await db.scalars(select(TrainingRun).where(TrainingRun.status.in_(('preparing','running','finalizing','stopping'))))).all()
            for run in stale:
                stat_path=Path(f'/proc/{run.pid}/stat') if run.pid else None
                if stat_path and stat_path.exists() and stat_path.read_text().split(') ')[1].split()[19] == run.process_started:
                    raise RuntimeError('Recorded child still alive; start worker through systemd after cgroup cleanup')
                run.status='failed'; run.failure_stage='worker_restart'
                task=await db.get(Task,run.task_id)
                task.status='failed'; task.error_message='Worker restarted; prior attempt retained'
                if task.created_by:
                    db.add(Notification(
                        user_id=task.created_by,
                        title='训练任务失败',
                        message=f'{task.name}\n原因: Worker restarted; prior attempt retained',
                        type='error',
                    ))
            await db.commit()
            await recover_exports(db)
        while not STOP:
            try:
                async with async_session() as db:
                    pending=(await db.scalars(select(TrainingRun).where(TrainingRun.status=='pending',TrainingRun.cancel_requested==False).order_by(TrainingRun.id))).all()
                async with async_session() as db:
                    exports=(await db.execute(select(TrainingExport, TrainingRun.config_json)
                        .join(TrainingRun, TrainingRun.id == TrainingExport.run_id)
                        .where(TrainingExport.status=='pending', TrainingExport.cancel_requested==False)
                        .order_by(TrainingExport.id))).all()
                ran=False
                work = [(export, config, True) for export, config in exports]
                work.extend((run, run.config_json, False) for run in pending)
                for run, config, is_export in work:
                    spec=json.loads(config)
                    vendor=spec.get('vendor', 'nvidia')
                    requested=([run.gpu_index] if run.gpu_index is not None else []) if is_export else spec.get('requested_gpus', [spec['requested_gpu']] if spec.get('requested_gpu') is not None else [])
                    count=1 if is_export else spec.get('gpu_count',1)
                    try:
                        available=await asyncio.to_thread(free_gpus, vendor)
                    except (OSError, ValueError, subprocess.SubprocessError):
                        continue
                    selected=requested or available[:count]
                    if len(selected)!=count or not set(selected).issubset(available):
                        continue
                    with ExitStack() as stack:
                        try:
                            for gpu in sorted(selected): stack.enter_context(gpu_lease(gpu, vendor))
                            if not set(selected).issubset(await asyncio.to_thread(free_gpus, vendor)):
                                continue
                        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError):
                            continue
                        if is_export: await execute_export(run.id,selected[0],lambda: STOP)
                        else: await execute(run.id,selected)
                        ran=True
                    if ran or STOP:
                        break
            except Exception:
                traceback.print_exc()
            await asyncio.sleep(3)

if __name__=='__main__':
    signal.signal(signal.SIGTERM,stopping)
    signal.signal(signal.SIGINT,stopping)
    asyncio.run(main())
