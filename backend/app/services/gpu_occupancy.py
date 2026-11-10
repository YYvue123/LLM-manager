"""Logical GPU occupancy: explicit indexes, otherwise the GPUs the system actually allocates."""
from __future__ import annotations

BUSY_MEMORY_MB = 256


def pick_free_gpu_indexes(device_count: int, used: set[int], count: int) -> list[int]:
    if count <= 0 or device_count <= 0:
        return []
    free = [i for i in range(int(device_count)) if i not in used]
    if len(free) < count:
        return []
    return free[:count]


def resolve_gpu_indexes(
    explicit: list[int] | None,
    *,
    count: int,
    device_count: int,
    used: set[int],
    preferred: int | None = None,
) -> list[int]:
    """Prefer recorded indexes; otherwise pin preferred GPU or the lowest free cards."""
    cleaned: list[int] = []
    seen: set[int] = set()
    for idx in explicit or []:
        if not isinstance(idx, int) or idx < 0 or idx >= device_count or idx in seen:
            continue
        seen.add(idx)
        cleaned.append(idx)
    if cleaned:
        return cleaned
    need = max(int(count or 0), 1 if preferred is not None else 0)
    if need <= 0:
        return []
    if preferred is not None and 0 <= preferred < device_count and preferred not in used:
        if need == 1:
            return [preferred]
        rest = pick_free_gpu_indexes(device_count, used | {preferred}, need - 1)
        if len(rest) == need - 1:
            return [preferred] + rest
    return pick_free_gpu_indexes(device_count, used, need)


def occupied_gpu_indexes(explicit: list[int], used: set[int]) -> list[int]:
    return sorted({idx for idx in explicit if idx in used})


def hardware_gpu_stats(gpus: list[dict]) -> dict[int, dict]:
    stats: dict[int, dict] = {}
    for gpu in gpus or []:
        try:
            idx = int(gpu.get("index"))
        except (TypeError, ValueError):
            continue
        stats[idx] = {
            "memory_used_mb": gpu.get("memory_used_mb"),
            "memory_total_mb": gpu.get("memory_total_mb"),
            "memory_percent": gpu.get("memory_percent"),
            "utilization_percent": gpu.get("utilization_percent"),
        }
    return stats


def hardware_busy_assignments(gpus: list[dict], device_count: int) -> dict[int, list[dict]]:
    """Map nvidia-smi occupancy onto the same assignment shape used by tasks/models."""
    extra: dict[int, list[dict]] = {}
    for gpu in gpus or []:
        try:
            idx = int(gpu.get("index"))
        except (TypeError, ValueError):
            continue
        if idx < 0 or idx >= int(device_count or 0):
            continue
        processes = list(gpu.get("processes") or [])
        try:
            mem = float(gpu.get("memory_used_mb") or 0)
        except (TypeError, ValueError):
            mem = 0.0
        if gpu.get("vendor") == "ascend":
            from app.services.ascend_device import ascend_device_idle
            if ascend_device_idle(gpu):
                continue
        elif not processes and mem < BUSY_MEMORY_MB:
            continue
        items: list[dict] = []
        for proc in processes:
            try:
                pid = int(proc.get("pid") or 0)
            except (TypeError, ValueError):
                pid = 0
            items.append({
                "type": "process",
                "id": pid,
                "name": str(proc.get("name") or "GPU 进程"),
                "memory_used_mb": proc.get("memory_used_mb"),
                "eta_label": "硬件占用",
            })
        if not items:
            items.append({
                "type": "process",
                "id": -(idx + 1),
                "name": "NPU 忙碌或状态不可确认" if gpu.get("vendor") == "ascend" else f"显存占用 {int(mem)} MiB",
                "memory_used_mb": mem,
                "eta_label": "硬件占用",
            })
        extra[idx] = items
    return extra


def merge_hardware_assignments(usage: dict, extra: dict[int, list[dict]]) -> dict:
    assignments = usage.setdefault("gpu_assignments", {})
    for idx, items in extra.items():
        existing = assignments.setdefault(idx, [])
        if any(item.get("type") in {"task", "model"} for item in existing):
            continue
        seen = {(item.get("type"), item.get("id")) for item in existing}
        for item in items:
            key = (item.get("type"), item.get("id"))
            if key in seen:
                continue
            existing.append(item)
            seen.add(key)
    return usage
