"""
模型调度服务：能力匹配 + 负载感知排序
- 按能力/场景标签筛选基础模型与微调模型
- 结合显存、部署状态与系统 GPU 负载排序候选
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BaseModel as BaseModelRecord, FinetunedModel


def _parse_tags(s: str | None) -> list[str]:
    if not s:
        return []
    try:
        out = json.loads(s)
        return [str(x) for x in out] if isinstance(out, list) else []
    except Exception:
        return []


def _tags_contain(tags_json: str | None, required: list[str]) -> bool:
    if not required:
        return True
    tag_list = _parse_tags(tags_json)
    return all(r in tag_list for r in required)


async def get_gpu_load_for_schedule() -> dict[str, Any]:
    """获取当前 GPU 负载（用于调度排序），失败返回空"""
    try:
        from app.api.system_monitor import _get_gpu_info
        gpu = await _get_gpu_info()
        if not gpu.get("available") or not gpu.get("gpus"):
            return {"avg_utilization": 0, "gpu_count": 0}
        gpus = gpu["gpus"]
        total = sum(g.get("utilization_percent") or 0 for g in gpus)
        return {"avg_utilization": round(total / len(gpus), 1), "gpu_count": len(gpus)}
    except Exception:
        return {"avg_utilization": 0, "gpu_count": 0}


async def search_candidates(
    db: AsyncSession,
    capability_codes: list[str] | None = None,
    scenario_codes: list[str] | None = None,
    source: str = "both",  # base, finetuned, both
    max_vram_gb: float | None = None,
    limit: int = 20,
) -> list[dict]:
    """
    按能力/场景筛选模型候选，返回基础模型与/或微调模型。
    不按负载排序，仅筛选。
    """
    capability_codes = capability_codes or []
    scenario_codes = scenario_codes or []
    out: list[dict] = []

    if source in ("base", "both"):
        q = select(BaseModelRecord)
        result = await db.execute(q)
        for m in result.scalars().all():
            if not _tags_contain(getattr(m, "capability_tags", None), capability_codes):
                continue
            if not _tags_contain(getattr(m, "scenario_tags", None), scenario_codes):
                continue
            vram = getattr(m, "vram_gb", None)
            if max_vram_gb is not None and vram is not None and vram > max_vram_gb:
                continue
            out.append({
                "model_type": "base",
                "id": m.id,
                "name": m.name,
                "version": getattr(m, "version", ""),
                "vram_gb": vram,
                "quantization_type": getattr(m, "quantization_type", "") or "",
                "hardware_type": getattr(m, "hardware_type", "nvidia") or "nvidia",
                "capability_tags": _parse_tags(getattr(m, "capability_tags", None)),
                "scenario_tags": _parse_tags(getattr(m, "scenario_tags", None)),
                "deployed": False,
                "endpoint": None,
            })
            if len(out) >= limit:
                return out

    if source in ("finetuned", "both"):
        q = select(FinetunedModel)
        result = await db.execute(q)
        for m in result.scalars().all():
            if not _tags_contain(getattr(m, "capability_tags", None), capability_codes):
                continue
            if not _tags_contain(getattr(m, "scenario_tags", None), scenario_codes):
                continue
            vram = getattr(m, "vram_gb", None)
            if max_vram_gb is not None and vram is not None and vram > max_vram_gb:
                continue
            out.append({
                "model_type": "finetuned",
                "id": m.id,
                "name": m.name,
                "version": getattr(m, "version", ""),
                "vram_gb": vram,
                "quantization_type": getattr(m, "quantization_type", "") or "",
                "hardware_type": getattr(m, "hardware_type", "nvidia") or "nvidia",
                "capability_tags": _parse_tags(getattr(m, "capability_tags", None)),
                "scenario_tags": _parse_tags(getattr(m, "scenario_tags", None)),
                "deployed": bool(getattr(m, "deployed", False)),
                "endpoint": getattr(m, "endpoint", None) or None,
            })
            if len(out) >= limit:
                return out

    return out


async def schedule_rank(
    db: AsyncSession,
    capability_codes: list[str] | None = None,
    scenario_codes: list[str] | None = None,
    source: str = "both",
    max_vram_gb: float | None = None,
    top_k: int = 5,
) -> dict:
    """
    能力匹配 + 负载感知排序：返回排序后的候选列表与当前 GPU 负载。
    排序规则：已部署优先 -> 显存小的优先。
    """
    candidates = await search_candidates(db, capability_codes, scenario_codes, source, max_vram_gb, limit=top_k * 3)
    load_info = await get_gpu_load_for_schedule()

    def score(item: dict) -> tuple:
        deployed = 1 if item.get("deployed") else 0
        vram = item.get("vram_gb")
        vram_val = float(vram) if vram is not None else 999.0
        return (-deployed, vram_val)

    candidates.sort(key=score)
    ranked = candidates[:top_k]
    return {
        "candidates": ranked,
        "gpu_load": load_info,
        "total_matched": len(candidates),
    }
