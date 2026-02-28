"""系统硬件监控 API - 跨平台 Windows/Ubuntu"""
import asyncio
import platform
import socket
import subprocess
from fastapi import APIRouter, Depends
from app.api.deps import require_permission
from app.models import User

router = APIRouter()


def _get_cpu_info():
    """CPU 信息 - psutil 跨平台"""
    try:
        import psutil
        per_cpu = psutil.cpu_percent(interval=0.3, percpu=True) or []
        percent = sum(per_cpu) / len(per_cpu) if per_cpu else psutil.cpu_percent(interval=0)
        freq = psutil.cpu_freq()
        return {
            "usage_percent": round(percent, 1),
            "per_cpu": [round(p, 1) for p in per_cpu],
            "physical_cores": psutil.cpu_count(logical=False) or 0,
            "logical_cores": psutil.cpu_count() or 0,
            "freq_mhz": round(freq.current, 1) if freq else None,
            "freq_min_mhz": round(freq.min, 1) if freq and freq.min else None,
            "freq_max_mhz": round(freq.max, 1) if freq and freq.max else None,
        }
    except Exception as e:
        return {"error": str(e)}


def _get_memory_info():
    """内存信息 - psutil 跨平台"""
    try:
        import psutil
        v = psutil.virtual_memory()
        return {
            "total_gb": round(v.total / (1024**3), 2),
            "available_gb": round(v.available / (1024**3), 2),
            "used_gb": round(v.used / (1024**3), 2),
            "percent": round(v.percent, 1),
        }
    except Exception as e:
        return {"error": str(e)}


def _get_swap_info():
    """Swap 信息 - Linux 有，Windows 无"""
    try:
        import psutil
        s = psutil.swap_memory()
        return {
            "total_gb": round(s.total / (1024**3), 2),
            "used_gb": round(s.used / (1024**3), 2),
            "free_gb": round(s.free / (1024**3), 2),
            "percent": round(s.percent, 1),
        }
    except Exception as e:
        return {"error": str(e)}


def _get_disk_info():
    """磁盘分区及使用率"""
    try:
        import psutil
        parts = []
        for p in psutil.disk_partitions(all=False):
            try:
                u = psutil.disk_usage(p.mountpoint)
                parts.append({
                    "device": p.device,
                    "mountpoint": p.mountpoint,
                    "fstype": p.fstype,
                    "total_gb": round(u.total / (1024**3), 2),
                    "used_gb": round(u.used / (1024**3), 2),
                    "free_gb": round(u.free / (1024**3), 2),
                    "percent": round(u.percent, 1),
                })
            except (PermissionError, OSError):
                continue
        return {"partitions": parts}
    except Exception as e:
        return {"error": str(e)}


def _get_network_info():
    """网络 IO 统计"""
    try:
        import psutil
        net = psutil.net_io_counters()
        if not net:
            return {}
        return {
            "bytes_sent": net.bytes_sent,
            "bytes_recv": net.bytes_recv,
            "packets_sent": net.packets_sent,
            "packets_recv": net.packets_recv,
            "errin": net.errin,
            "errout": net.errout,
            "dropin": net.dropin,
            "dropout": net.dropout,
        }
    except Exception as e:
        return {"error": str(e)}


def _get_load_average():
    """负载 - Linux 有 load average，Windows 无"""
    try:
        import psutil
        load = psutil.getloadavg()
        return [round(x, 2) for x in load] if load else None
    except (AttributeError, OSError):
        return None


def _get_boot_time():
    """系统启动时间"""
    try:
        import psutil
        from datetime import datetime
        return datetime.fromtimestamp(psutil.boot_time()).isoformat()
    except Exception as e:
        return str(e)


def _get_process_count():
    """进程数"""
    try:
        import psutil
        return len(psutil.pids())
    except Exception as e:
        return None


def _get_disk_io():
    """磁盘 IO 读写"""
    try:
        import psutil
        io = psutil.disk_io_counters()
        if not io:
            return {}
        return {
            "read_bytes": io.read_bytes,
            "write_bytes": io.write_bytes,
            "read_count": io.read_count,
            "write_count": io.write_count,
        }
    except Exception as e:
        return {"error": str(e)}


def _get_sensors():
    """温度/风扇 - Linux 较多，Windows 部分支持"""
    try:
        import psutil
        temps = psutil.sensors_temperatures()
        fans = psutil.sensors_fans()
        if not temps and not fans:
            return {}
        out = {}
        if temps:
            out["temperatures"] = {
                name: [{"label": t.label or f"#{i}", "current": t.current, "high": t.high, "critical": t.critical}
                       for i, t in enumerate(entries)]
                for name, entries in temps.items()
            }
        if fans:
            out["fans"] = {
                name: [{"label": f.label or f"#{i}", "current": f.current} for i, f in enumerate(entries)]
                for name, entries in fans.items()
            }
        return out
    except (AttributeError, Exception):
        return {}


async def _get_gpu_info():
    """NVIDIA GPU - nvidia-smi 在 Windows 和 Linux 均可用"""
    try:
        # nvidia-smi --query-gpu=... 输出 CSV，跨平台
        proc = await asyncio.create_subprocess_exec(
            "nvidia-smi",
            "--query-gpu=index,name,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu,power.draw",
            "--format=csv,noheader,nounits",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0 or not stdout:
            return {"gpus": [], "available": False}
        lines = stdout.decode("utf-8", errors="ignore").strip().split("\n")
        gpus = []
        for line in lines:
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 8:
                gpus.append({
                    "index": int(parts[0]) if parts[0].isdigit() else 0,
                    "name": parts[1],
                    "memory_total_mb": float(parts[2]) if parts[2].replace(".", "").isdigit() else 0,
                    "memory_used_mb": float(parts[3]) if parts[3].replace(".", "").isdigit() else 0,
                    "memory_free_mb": float(parts[4]) if parts[4].replace(".", "").isdigit() else 0,
                    "utilization_percent": float(parts[5]) if parts[5].replace(".", "").isdigit() else 0,
                    "temperature_c": float(parts[6]) if parts[6].replace(".", "").isdigit() else None,
                    "power_w": float(parts[7]) if parts[7].replace(".", "").isdigit() else None,
                })
        return {"gpus": gpus, "available": True}
    except FileNotFoundError:
        return {"gpus": [], "available": False}
    except Exception as e:
        return {"gpus": [], "available": False, "error": str(e)}


def _get_system_info():
    """系统基本信息"""
    return {
        "platform": platform.system(),
        "platform_release": platform.release(),
        "platform_version": platform.version(),
        "hostname": socket.gethostname(),
        "architecture": platform.machine(),
        "processor": platform.processor() or platform.machine(),
        "python_version": platform.python_version(),
    }


@router.get("/stats")
async def get_system_stats(
    _: User = Depends(require_permission("system_monitor:view")),
):
    """获取系统硬件监控数据 - Windows/Ubuntu 兼容"""
    gpu = await _get_gpu_info()
    return {
        "system": _get_system_info(),
        "cpu": _get_cpu_info(),
        "memory": _get_memory_info(),
        "swap": _get_swap_info(),
        "disk": _get_disk_info(),
        "disk_io": _get_disk_io(),
        "network": _get_network_info(),
        "load_avg": _get_load_average(),
        "boot_time": _get_boot_time(),
        "process_count": _get_process_count(),
        "sensors": _get_sensors(),
        "gpu": gpu,
    }
