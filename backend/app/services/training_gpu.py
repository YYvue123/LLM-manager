"""Local advisory GPU leases shared by training and model deployment."""
from contextlib import contextmanager
import os
from pathlib import Path
import signal
import subprocess
import time
from app.config import settings

BUSY_MEMORY_MB = 256
SERVING_PROCESS_MARKERS = ('vllm', 'xinference')

class GpuReservedError(RuntimeError):
    pass

class GpuBusyError(RuntimeError):
    pass

def _smi():
    return settings.NVIDIA_SMI_PATH or '/usr/bin/nvidia-smi'

@contextmanager
def gpu_lease(index, vendor="nvidia"):
    import fcntl
    root = Path(settings.TRAINING_RUNS_ROOT) / 'locks'
    root.mkdir(parents=True, exist_ok=True)
    prefix = 'npu' if vendor == 'ascend' else 'gpu'
    with (root / f'{prefix}-{int(index)}.lock').open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise GpuReservedError(f'GPU {index} is reserved by a training/deployment operation')
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)

def free_gpus(vendor="nvidia"):
    if vendor == "ascend":
        from app.services.ascend_device import ascend_device_idle, read_ascend_devices

        return [card["index"] for card in read_ascend_devices() if ascend_device_idle(card)]
    command = _smi()
    result = subprocess.run([command, '--query-gpu=index,memory.used,memory.total',
        '--format=csv,noheader,nounits'], capture_output=True, text=True, check=True, timeout=10)
    apps = subprocess.run([command, '--query-compute-apps=gpu_uuid', '--format=csv,noheader'],
        capture_output=True, text=True, check=True, timeout=10)
    uuid_result = subprocess.run([command, '--query-gpu=index,uuid', '--format=csv,noheader'],
        capture_output=True, text=True, check=True, timeout=10)
    busy = set(apps.stdout.splitlines())
    uuids = {int(line.split(',')[0]):line.split(',')[1].strip() for line in uuid_result.stdout.splitlines()}
    return [int(i) for i, used, total in (line.split(',') for line in result.stdout.splitlines())
            if int(used) < BUSY_MEMORY_MB and int(total) >= 20000 and uuids[int(i)] not in busy]

def gpu_compute_apps():
    from app.services.device_info import _parse_compute_apps_csv, _parse_gpu_uuid_map
    command = _smi()
    uuid_result = subprocess.run([command, '--query-gpu=index,uuid', '--format=csv,noheader'],
        capture_output=True, text=True, check=True, timeout=10)
    apps = subprocess.run(
        [command, '--query-compute-apps=gpu_uuid,pid,process_name,used_gpu_memory',
         '--format=csv,noheader,nounits'],
        capture_output=True, text=True, check=True, timeout=10,
    )
    return _parse_compute_apps_csv(apps.stdout, _parse_gpu_uuid_map(uuid_result.stdout))

def gpu_memory_used_mb():
    command = _smi()
    result = subprocess.run([command, '--query-gpu=index,memory.used',
        '--format=csv,noheader,nounits'], capture_output=True, text=True, check=True, timeout=10)
    used = {}
    for line in result.stdout.splitlines():
        parts = [part.strip() for part in line.split(',')]
        if len(parts) < 2:
            continue
        try:
            used[int(parts[0])] = float(parts[1])
        except ValueError:
            continue
    return used

def gpu_is_free(index, memory_threshold_mb=BUSY_MEMORY_MB):
    idx = int(index)
    return gpu_memory_used_mb().get(idx, 0) < memory_threshold_mb and not gpu_compute_apps().get(idx)

def wait_gpu_released(index, timeout=20, interval=1.0, vendor="nvidia"):
    deadline = time.monotonic() + timeout
    while True:
        try:
            idle = index in free_gpus(vendor) if vendor == "ascend" else gpu_is_free(index)
            if idle:
                return True
        except Exception:
            return False
        if time.monotonic() >= deadline:
            return False
        time.sleep(interval)

def is_serving_process_name(name):
    lowered = str(name or '').lower()
    return any(marker in lowered for marker in SERVING_PROCESS_MARKERS)

def signal_serving_processes(index, sig=signal.SIGTERM):
    for app in gpu_compute_apps().get(int(index), []):
        if not is_serving_process_name(app.get('name')):
            continue
        pid = int(app.get('pid') or 0)
        if pid <= 1:
            continue
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            continue

def assert_gpu_runtime_free(index):
    try:
        if gpu_is_free(index):
            return
    except Exception:
        return
    raise GpuBusyError(f'GPU {index} 显存仍被占用，请先停止该卡上的模型后再部署')


def ascend_runtime_indexes(indexes, expected_devices=None):
    from app.services.ascend_device import ascend_device_idle, read_ascend_devices

    available = {card["index"]: card["runtime_index"] for card in read_ascend_devices() if ascend_device_idle(card)}
    if any(index not in available for index in indexes):
        raise GpuBusyError("所选昇腾 NPU 忙碌、离线或无法确认设备状态")
    if expected_devices is not None and any(expected_devices.get(str(index)) != available[index] for index in indexes):
        raise GpuBusyError("昇腾设备编号已变化，请同步真实节点并重新提交任务")
    return [available[index] for index in indexes]
