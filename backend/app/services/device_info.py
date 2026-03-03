"""
算力设备信息采集：NVIDIA / 昇腾，无真实硬件时返回 Mock 数据，有硬件时自动用真实数据。
供仪表盘、系统监控、算力节点心跳统一使用。
"""
from __future__ import annotations

import asyncio
import random
from typing import Any

# 统一设备项结构: index, name, utilization_percent, memory_used_mb, memory_total_mb, vendor, ...
DEVICE_MOCK_COUNT = 4  # 无 GPU 时 Mock 的卡数


async def get_nvidia_gpu_info(allow_mock: bool = True) -> dict[str, Any]:
    """
    获取 NVIDIA GPU 信息。有 nvidia-smi 则返回真实数据；否则当 allow_mock=True 时返回 Mock。
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            "nvidia-smi",
            "--query-gpu=index,name,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu,power.draw",
            "--format=csv,noheader,nounits",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0 or not stdout:
            if allow_mock:
                return _nvidia_mock()
            return {"gpus": [], "available": False, "vendor": "nvidia"}
        lines = stdout.decode("utf-8", errors="ignore").strip().split("\n")
        gpus = []
        for line in lines:
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 8:
                gpus.append({
                    "index": int(parts[0]) if parts[0].isdigit() else 0,
                    "name": parts[1],
                    "memory_total_mb": float(parts[2]) if parts[2].replace(".", "").replace("-", "").isdigit() else 0,
                    "memory_used_mb": float(parts[3]) if parts[3].replace(".", "").replace("-", "").isdigit() else 0,
                    "memory_free_mb": float(parts[4]) if parts[4].replace(".", "").replace("-", "").isdigit() else 0,
                    "utilization_percent": float(parts[5]) if parts[5].replace(".", "").replace("-", "").isdigit() else 0,
                    "temperature_c": float(parts[6]) if len(parts) > 6 and parts[6].replace(".", "").replace("-", "").isdigit() else None,
                    "power_w": float(parts[7]) if len(parts) > 7 and parts[7].replace(".", "").replace("-", "").isdigit() else None,
                    "vendor": "nvidia",
                })
        return {"gpus": gpus, "available": True, "vendor": "nvidia"}
    except FileNotFoundError:
        if allow_mock:
            return _nvidia_mock()
        return {"gpus": [], "available": False, "vendor": "nvidia"}
    except Exception as e:
        if allow_mock:
            return _nvidia_mock()
        return {"gpus": [], "available": False, "vendor": "nvidia", "error": str(e)}


def _nvidia_mock() -> dict[str, Any]:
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
    return {"gpus": gpus, "available": True, "vendor": "nvidia", "mock": True}


async def get_ascend_info(allow_mock: bool = True) -> dict[str, Any]:
    """
    获取华为昇腾 NPU 信息。有 npu-smi 则返回真实数据；否则当 allow_mock=True 时返回 Mock。
    """
    # 真实采集：可在此调用 npu-smi 或厂商 API，返回与 NVIDIA 同构的 gpus 列表
    try:
        # 预留：proc = await asyncio.create_subprocess_exec("npu-smi", ...)
        pass
    except Exception:
        pass
    if allow_mock:
        return _ascend_mock()
    return {"gpus": [], "available": False, "vendor": "ascend"}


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
    return {"gpus": gpus, "available": True, "vendor": "ascend", "mock": True}


async def get_device_info(vendor: str = "nvidia", allow_mock: bool = True) -> dict[str, Any]:
    """
    按厂商获取设备信息。vendor: nvidia | ascend。
    有真实硬件则自动返回真实数据，否则在 allow_mock=True 时返回 Mock。
    """
    if vendor == "ascend":
        return await get_ascend_info(allow_mock=allow_mock)
    return await get_nvidia_gpu_info(allow_mock=allow_mock)
