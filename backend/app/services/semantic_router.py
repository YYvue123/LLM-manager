"""
语义路由服务：根据用户输入（文本/类型）匹配规则，返回建议场景、能力与多模型协作链。
- 关键词匹配：规则中关键词逗号分隔，输入包含任一即命中
- 多模型链：返回有序的 model_type + id 列表，用于协作推理
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RouteRule


def _parse_keywords(pattern: str) -> list[str]:
    return [k.strip().lower() for k in pattern.split(",") if k.strip()]


def _parse_model_chain(s: str | None) -> list[dict]:
    if not s:
        return []
    try:
        out = json.loads(s)
        return out if isinstance(out, list) else []
    except Exception:
        return []


async def route_by_text(
    db: AsyncSession,
    text: str,
    input_type: str = "text",  # text, telegraph, image 等，可用于扩展
) -> dict[str, Any]:
    """
    根据输入文本进行语义路由。
    返回：matched_rule_id, scenario_code, capability_code, model_chain, candidates。
    若无规则命中，model_chain 为空，candidates 可由调用方再按场景/能力调度。
    """
    text_lower = (text or "").strip().lower()
    r = await db.execute(
        select(RouteRule).order_by(RouteRule.sort_order.asc(), RouteRule.id.asc())
    )
    rules = r.scalars().all()
    for rule in rules:
        keywords = _parse_keywords(getattr(rule, "keyword_pattern", "") or "")
        if not keywords:
            continue
        if any(kw in text_lower for kw in keywords):
            return {
                "matched": True,
                "rule_id": rule.id,
                "rule_name": getattr(rule, "name", ""),
                "scenario_code": getattr(rule, "scenario_code", "") or "",
                "capability_code": getattr(rule, "capability_code", "") or "",
                "model_chain": _parse_model_chain(getattr(rule, "model_chain", None)),
            }
    return {
        "matched": False,
        "rule_id": None,
        "rule_name": None,
        "scenario_code": "",
        "capability_code": "",
        "model_chain": [],
    }
