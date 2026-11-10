"""
算力设备信息采集：NVIDIA / 昇腾，无真实硬件时可选返回 Mock 数据，有硬件时自动用真实数据。
供仪表盘、系统监控、算力节点心跳统一使用。
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import random
import re
import shutil
import subprocess
from typing import Any

logger = logging.getLogger(__name__)

# 统一设备项结构: index, name, utilization_percent, memory_used_mb, memory_total_mb, vendor, ...
DEVICE_MOCK_COUNT = 4  # 无 GPU 时 Mock 的卡数

_NVIDIA_SMI_QUERY = [
    "index",
    "name",
    "memory.total",
    "memory.used",
    "memory.free",
    "utilization.gpu",
    "temperature.gpu",
    "power.draw",
]
_NVIDIA_SMI_FALLBACK_PATHS = (
    "/usr/bin/nvidia-smi",
    "/usr/local/bin/nvidia-smi",
    "/usr/lib/wsl/lib/nvidia-smi",  # WSL2
)


def _resolve_nvidia_smi_path(explicit: str | None = None) -> str | None:
    """解析 nvidia-smi 可执行文件路径（systemd 等环境下 PATH 可能不含 /usr/bin）。"""
    if explicit and explicit.strip():
        return explicit.strip()
    found = shutil.which("nvidia-smi")
    if found:
        return found
    for path in _NVIDIA_SMI_FALLBACK_PATHS:
        if shutil.which(path) or __import__("os").path.isfile(path):
            return path
    return None


def _parse_nvidia_value(raw: str | None) -> float | None:
    """解析 nvidia-smi 数值，去掉 MiB/%/W 等单位；不把字符串当 CSV 再拆。"""
    if raw is None:
        return None
    text = raw.strip().strip("[]")
    if not text or text.upper() in ("N/A", "NOT SUPPORTED", "NONE", "NULL"):
        return None
    match = re.match(r"^[+-]?(\d+(?:\.\d+)?)", text.replace(",", ""))
    if not match:
        return None
    return float(match.group(1))


def normalize_gpu_memory(gpu: dict[str, Any]) -> dict[str, Any]:
    """
    统一显存单位为 MiB，占用率 = used / total * 100（限制在 0–100）。
    nvidia-smi 偶发把总量写成 GB（如 24），已用仍是 MiB（如 17385），此时把总量换成 MiB。
    """
    used = float(gpu.get("memory_used_mb") or 0)
    total = float(gpu.get("memory_total_mb") or 0)
    free_raw = gpu.get("memory_free_mb")
    free = float(free_raw) if free_raw is not None and str(free_raw) != "" else None

    # 总量像 GB、已用像 MiB：把总量（及合理范围内的空闲）换算成 MiB
    if 0 < total <= 512 and used > total * 2:
        total *= 1024.0
        if free is not None and 0 <= free <= 512:
            free *= 1024.0

    gpu["memory_used_mb"] = round(used, 1)
    gpu["memory_total_mb"] = round(total, 1)
    if free is not None:
        gpu["memory_free_mb"] = round(free, 1)
    if total > 0:
        gpu["memory_percent"] = int(round(min(100.0, max(0.0, used / total * 100.0))))
    else:
        gpu["memory_percent"] = 0
    return gpu


def _parse_nvidia_smi_csv(stdout: str) -> list[dict[str, Any]]:
    """解析 nvidia-smi CSV 输出；GPU 名称含逗号时，取首字段为 index、末 6 字段为指标、中间合并为 name。"""
    gpus: list[dict[str, Any]] = []
    reader = csv.reader(io.StringIO(stdout.strip()))
    for row in reader:
        if len(row) < 7:
            continue
        index_raw = row[0].strip()
        mem_total, mem_used, mem_free, util, temp_raw, power_raw = [c.strip() for c in row[-6:]]
        name = ",".join(row[1:-6]).strip()
        try:
            index = int(index_raw)
        except ValueError:
            index = len(gpus)
        gpus.append({
            "index": index,
            "name": name,
            "memory_total_mb": _parse_nvidia_value(mem_total) or 0,
            "memory_used_mb": _parse_nvidia_value(mem_used) or 0,
            "memory_free_mb": _parse_nvidia_value(mem_free) or 0,
            "utilization_percent": _parse_nvidia_value(util) or 0,
            "temperature_c": _parse_nvidia_value(temp_raw),
            "power_w": _parse_nvidia_value(power_raw),
            "vendor": "nvidia",
        })
        normalize_gpu_memory(gpus[-1])
    return gpus


def _parse_gpu_uuid_map(stdout: str) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for line in stdout.strip().splitlines():
        parts = [p.strip() for p in line.split(",", 1)]
        if len(parts) != 2:
            continue
        try:
            mapping[parts[1]] = int(parts[0])
        except ValueError:
            continue
    return mapping


def _parse_compute_apps_csv(stdout: str, uuid_to_index: dict[str, int]) -> dict[int, list[dict[str, Any]]]:
    by_index: dict[int, list[dict[str, Any]]] = {}
    reader = csv.reader(io.StringIO(stdout.strip()))
    for row in reader:
        if len(row) < 4:
            continue
        uuid, pid_raw, name = row[0].strip(), row[1].strip(), ",".join(row[2:-1]).strip() or row[2].strip()
        mem = _parse_nvidia_value(row[-1])
        idx = uuid_to_index.get(uuid)
        if idx is None:
            continue
        try:
            pid = int(pid_raw)
        except ValueError:
            pid = 0
        by_index.setdefault(idx, []).append({
            "pid": pid,
            "name": name,
            "memory_used_mb": round(mem or 0, 1),
        })
    return by_index


async def _attach_compute_apps(smi: str, gpus: list[dict[str, Any]]) -> None:
    if not gpus:
        return
    try:
        uuid_proc = await asyncio.create_subprocess_exec(
            smi, "--query-gpu=index,uuid", "--format=csv,noheader",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        apps_proc = await asyncio.create_subprocess_exec(
            smi,
            "--query-compute-apps=gpu_uuid,pid,process_name,used_gpu_memory",
            "--format=csv,noheader,nounits",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        uuid_out, _ = await uuid_proc.communicate()
        apps_out, _ = await apps_proc.communicate()
        uuid_map = _parse_gpu_uuid_map(uuid_out.decode("utf-8", errors="ignore"))
        by_index = _parse_compute_apps_csv(apps_out.decode("utf-8", errors="ignore"), uuid_map)
        for gpu in gpus:
            gpu["processes"] = by_index.get(gpu.get("index"), [])
    except Exception:
        logger.exception("nvidia-smi compute-apps 采集失败")
        for gpu in gpus:
            gpu.setdefault("processes", [])


async def get_nvidia_gpu_info(allow_mock: bool = True, nvidia_smi_path: str | None = None) -> dict[str, Any]:
    """
    获取 NVIDIA GPU 信息。有 nvidia-smi 则返回真实数据；
    仅当找不到 nvidia-smi 且 allow_mock=True 时返回 Mock。
    若已安装 nvidia-smi 但执行失败，返回错误信息而非 Mock。
    """
    smi = _resolve_nvidia_smi_path(nvidia_smi_path)
    if not smi:
        logger.warning("nvidia-smi 未找到，allow_mock=%s", allow_mock)
        if allow_mock:
            return _nvidia_mock("nvidia-smi 未在 PATH 或常见路径中找到")
        return {"gpus": [], "available": False, "vendor": "nvidia", "error": "nvidia-smi not found"}

    try:
        proc = await asyncio.create_subprocess_exec(
            smi,
            "--query-gpu=" + ",".join(_NVIDIA_SMI_QUERY),
            "--format=csv,noheader,nounits",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        out_text = stdout.decode("utf-8", errors="ignore").strip()
        err_text = stderr.decode("utf-8", errors="ignore").strip()

        if proc.returncode != 0 or not out_text:
            msg = err_text or f"nvidia-smi exit code {proc.returncode}"
            logger.warning("nvidia-smi 执行失败 (%s): %s", smi, msg)
            return {
                "gpus": [],
                "available": False,
                "vendor": "nvidia",
                "error": msg,
                "nvidia_smi": smi,
            }

        gpus = _parse_nvidia_smi_csv(out_text)
        if not gpus:
            logger.warning("nvidia-smi 输出无法解析 (%s): %r", smi, out_text[:200])
            return {
                "gpus": [],
                "available": False,
                "vendor": "nvidia",
                "error": "nvidia-smi output parse failed",
                "nvidia_smi": smi,
            }
        await _attach_compute_apps(smi, gpus)
        return {"gpus": gpus, "available": True, "vendor": "nvidia", "mock": False, "nvidia_smi": smi}
    except Exception as e:
        logger.exception("nvidia-smi 调用异常 (%s)", smi)
        return {
            "gpus": [],
            "available": False,
            "vendor": "nvidia",
            "error": str(e),
            "nvidia_smi": smi,
        }


def _nvidia_mock(reason: str = "") -> dict[str, Any]:
    """无 NVIDIA 环境时的 Mock 数据，便于开发/演示。"""
    gpus = []
    for i in range(DEVICE_MOCK_COUNT):
        total = 24 * 1024  # 24GB
        used = int(total * (0.2 + random.random() * 0.5))
        gpus.append({
            "index": i,
            "name": f"NVIDIA Mock GPU {i}",
            "memory_total_mb": total,
            "memory_used_mb": used,
            "memory_free_mb": total - used,
            "utilization_percent": round(20 + random.random() * 60, 1),
            "temperature_c": 45 + random.randint(0, 25),
            "power_w": 80 + random.randint(0, 120),
            "vendor": "nvidia",
        })
        normalize_gpu_memory(gpus[-1])
    return {
        "gpus": gpus,
        "available": True,
        "vendor": "nvidia",
        "mock": True,
        "mock_reason": reason or "nvidia-smi unavailable",
    }


async def get_ascend_info(allow_mock: bool = True) -> dict[str, Any]:
    from app.services.ascend_device import read_ascend_devices

    try:
        gpus = await asyncio.to_thread(read_ascend_devices)
        return {"gpus": gpus, "available": True, "vendor": "ascend"}
    except FileNotFoundError as exc:
        if allow_mock:
            return _ascend_mock()
        error = str(exc)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        error = str(exc)
    return {"gpus": [], "available": False, "vendor": "ascend", "error": error}


def _ascend_mock() -> dict[str, Any]:
    """无昇腾环境时的 Mock 数据。"""
    gpus = []
    for i in range(2):
        total = 32 * 1024  # 32GB 典型昇腾卡
        used = int(total * (0.1 + random.random() * 0.4))
        gpus.append({
            "index": i,
            "name": f"Ascend Mock NPU {i}",
            "memory_total_mb": total,
            "memory_used_mb": used,
            "memory_free_mb": total - used,
            "utilization_percent": round(10 + random.random() * 50, 1),
            "temperature_c": 50 + random.randint(0, 20),
            "power_w": None,
            "vendor": "ascend",
        })
        normalize_gpu_memory(gpus[-1])
    return {"gpus": gpus, "available": True, "vendor": "ascend", "mock": True}


async def get_device_info(
    vendor: str = "nvidia",
    allow_mock: bool = True,
    nvidia_smi_path: str | None = None,
) -> dict[str, Any]:
    """
    按厂商获取设备信息。vendor: nvidia | ascend。
    有真实硬件则自动返回真实数据，否则在 allow_mock=True 时返回 Mock。
    """
    if vendor == "ascend":
        return await get_ascend_info(allow_mock=allow_mock)
    if vendor == "nvidia":
        return await get_nvidia_gpu_info(allow_mock=allow_mock, nvidia_smi_path=nvidia_smi_path)
    return {"gpus": [], "available": False, "vendor": vendor, "error": "Unsupported device vendor"}


def is_local_compute_host(host: str | None) -> bool:
    import socket
    from app.config import settings

    return (host or "").strip().lower() in {
        "", "localhost", "127.0.0.1", "::1", socket.gethostname().lower(),
        settings.TRAINING_NODE_HOST.lower(),
    }


async def get_local_device_groups():
    from app.config import settings

    return await asyncio.gather(
        get_device_info("nvidia", allow_mock=False, nvidia_smi_path=settings.NVIDIA_SMI_PATH or None),
        get_device_info("ascend", allow_mock=False),
    )


async def get_local_device_info(allow_mock=False):
    nvidia, ascend = await get_local_device_groups()
    if not nvidia["available"] and not ascend["available"]:
        if allow_mock and nvidia.get("error") == "nvidia-smi not found" and ascend.get("error") == "npu-smi not found":
            return _nvidia_mock("nvidia-smi 未在 PATH 或常见路径中找到")
        return {**nvidia, "error": " / ".join(info["error"] for info in (nvidia, ascend) if info.get("error"))}
    return {
        **nvidia, "available": True, "error": None,
        "gpus": [dict(gpu, vendor=group["vendor"]) for group in (nvidia, ascend) for gpu in group["gpus"]],
    }
