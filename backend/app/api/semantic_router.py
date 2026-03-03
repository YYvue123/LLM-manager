"""语义路由与多模型协作链 API"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, asc
from pydantic import BaseModel as PydanticBase

from app.database import get_db
from app.models import User, RouteRule
from app.api.deps import require_permission
from app.services.semantic_router import route_by_text

router = APIRouter()


class RouteRequest(PydanticBase):
    text: str = ""
    input_type: str = "text"


@router.post("/route")
async def api_route_post(
    body: RouteRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("schedule:view")),
):
    """语义路由：根据输入文本返回建议的场景、能力与模型链（POST body）"""
    return await route_by_text(db, body.text or "", body.input_type or "text")


@router.get("/route")
async def api_route_get(
    text: str = Query("", description="用户输入文本"),
    input_type: str = Query("text", description="输入类型"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("schedule:view")),
):
    """语义路由（GET，短文本）"""
    return await route_by_text(db, text or "", input_type or "text")


class RouteRuleCreate(PydanticBase):
    name: str
    keyword_pattern: str  # 逗号分隔关键词
    scenario_code: str = ""
    capability_code: str = ""
    model_chain: list[dict] = []  # [{"model_type":"finetuned","id":1}, ...]
    sort_order: int = 0


class RouteRuleUpdate(PydanticBase):
    name: str | None = None
    keyword_pattern: str | None = None
    scenario_code: str | None = None
    capability_code: str | None = None
    model_chain: list[dict] | None = None
    sort_order: int | None = None


@router.get("/rules")
async def list_route_rules(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("capability:list")),
):
    """路由规则列表"""
    import json
    r = await db.execute(select(RouteRule).order_by(asc(RouteRule.sort_order), asc(RouteRule.id)))
    items = r.scalars().all()
    out = []
    for rule in items:
        chain = getattr(rule, "model_chain", None) or "[]"
        try:
            chain_list = json.loads(chain) if isinstance(chain, str) else chain
        except Exception:
            chain_list = []
        out.append({
            "id": rule.id,
            "name": getattr(rule, "name", ""),
            "keyword_pattern": getattr(rule, "keyword_pattern", ""),
            "scenario_code": getattr(rule, "scenario_code", "") or "",
            "capability_code": getattr(rule, "capability_code", "") or "",
            "model_chain": chain_list,
            "sort_order": getattr(rule, "sort_order", 0),
        })
    return {"items": out}


@router.post("/rules")
async def create_route_rule(
    data: RouteRuleCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("capability:create")),
):
    import json
    rule = RouteRule(
        name=data.name,
        keyword_pattern=data.keyword_pattern,
        scenario_code=data.scenario_code or "",
        capability_code=data.capability_code or "",
        model_chain=json.dumps(data.model_chain if isinstance(data.model_chain, list) else []),
        sort_order=data.sort_order,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return {"id": rule.id, "name": rule.name}


@router.put("/rules/{rule_id}")
async def update_route_rule(
    rule_id: int,
    data: RouteRuleUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("capability:edit")),
):
    import json
    r = await db.execute(select(RouteRule).where(RouteRule.id == rule_id))
    rule = r.scalar_one_or_none()
    if not rule:
        raise HTTPException(404, "规则不存在")
    if data.name is not None:
        rule.name = data.name
    if data.keyword_pattern is not None:
        rule.keyword_pattern = data.keyword_pattern
    if data.scenario_code is not None:
        rule.scenario_code = data.scenario_code
    if data.capability_code is not None:
        rule.capability_code = data.capability_code
    if data.model_chain is not None:
        rule.model_chain = json.dumps(data.model_chain)
    if data.sort_order is not None:
        rule.sort_order = data.sort_order
    await db.commit()
    return {"message": "更新成功"}


@router.delete("/rules/{rule_id}")
async def delete_route_rule(
    rule_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("capability:delete")),
):
    r = await db.execute(select(RouteRule).where(RouteRule.id == rule_id))
    rule = r.scalar_one_or_none()
    if not rule:
        raise HTTPException(404, "规则不存在")
    await db.delete(rule)
    await db.commit()
    return {"message": "删除成功"}
