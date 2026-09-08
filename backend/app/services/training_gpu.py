"""Local advisory GPU leases shared by training and model deployment."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
from app.config import settings

@contextmanager
def gpu_lease(index):
    import fcntl
    root = Path(settings.TRAINING_RUNS_ROOT) / 'locks'
    root.mkdir(parents=True, exist_ok=True)
    with (root / f'gpu-{int(index)}.lock').open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(f'GPU {index} is reserved by a training/deployment operation')
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)

def free_gpus():
    command = settings.NVIDIA_SMI_PATH or '/usr/bin/nvidia-smi'
    result = subprocess.run([command, '--query-gpu=index,memory.used,memory.total',
        '--format=csv,noheader,nounits'], capture_output=True, text=True, check=True, timeout=10)
    apps = subprocess.run([command, '--query-compute-apps=gpu_uuid', '--format=csv,noheader'],
        capture_output=True, text=True, check=True, timeout=10)
    uuid_result = subprocess.run([command, '--query-gpu=index,uuid', '--format=csv,noheader'],
        capture_output=True, text=True, check=True, timeout=10)
    busy = set(apps.stdout.splitlines())
    uuids = {int(line.split(',')[0]):line.split(',')[1].strip() for line in uuid_result.stdout.splitlines()}
    return [int(i) for i, used, total in (line.split(',') for line in result.stdout.splitlines())
            if int(used) < 256 and int(total) >= 20000 and uuids[int(i)] not in busy]
