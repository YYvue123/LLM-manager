"""Logical GPU occupancy: explicit indexes, otherwise the GPUs the system actually allocates."""
from __future__ import annotations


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
