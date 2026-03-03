"""业务场景管理 API - 模型能力映射顶层"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, asc
from pydantic import BaseModel as PydanticBase

from app.database import get_db
from app.models import Scenario
from app.api.deps import require_permission
from app.models import User

router = APIRouter()


class ScenarioCreate(PydanticBase):
    code: str
    name: str
    description: str = ""
    sort_order: int = 0


class ScenarioUpdate(PydanticBase):
    code: str | None = None
    name: str | None = None
    description: str | None = None
    sort_order: int | None = None


@router.get("")
async def list_scenarios(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("scenario:list")),
):
    r = await db.execute(select(Scenario).order_by(asc(Scenario.sort_order), asc(Scenario.id)))
    items = r.scalars().all()
    return [{"id": s.id, "code": s.code, "name": s.name, "description": s.description or "", "sort_order": s.sort_order} for s in items]


@router.get("/options")
async def list_scenario_options(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("scenario:list")),
):
    r = await db.execute(select(Scenario).order_by(asc(Scenario.sort_order)))
    items = r.scalars().all()
    return [{"code": s.code, "name": s.name} for s in items]


@router.get("/{scenario_id}")
async def get_scenario(
    scenario_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("scenario:view")),
):
    r = await db.execute(select(Scenario).where(Scenario.id == scenario_id))
    s = r.scalar_one_or_none()
    if not s:
        raise HTTPException(404, "场景不存在")
    return {"id": s.id, "code": s.code, "name": s.name, "description": s.description or "", "sort_order": s.sort_order}


@router.post("")
async def create_scenario(
    data: ScenarioCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("scenario:create")),
):
    r = await db.execute(select(Scenario).where(Scenario.code == data.code))
    if r.scalar_one_or_none():
        raise HTTPException(400, "场景 code 已存在")
    s = Scenario(code=data.code, name=data.name, description=data.description, sort_order=data.sort_order)
    db.add(s)
    await db.commit()
    await db.refresh(s)
    return {"id": s.id, "code": s.code, "name": s.name}


@router.put("/{scenario_id}")
async def update_scenario(
    scenario_id: int,
    data: ScenarioUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("scenario:edit")),
):
    r = await db.execute(select(Scenario).where(Scenario.id == scenario_id))
    s = r.scalar_one_or_none()
    if not s:
        raise HTTPException(404, "场景不存在")
    if data.code is not None:
        r2 = await db.execute(select(Scenario).where(Scenario.code == data.code, Scenario.id != scenario_id))
        if r2.scalar_one_or_none():
            raise HTTPException(400, "场景 code 已存在")
        s.code = data.code
    if data.name is not None:
        s.name = data.name
    if data.description is not None:
        s.description = data.description
    if data.sort_order is not None:
        s.sort_order = data.sort_order
    await db.commit()
    return {"message": "更新成功"}


@router.delete("/{scenario_id}")
async def delete_scenario(
    scenario_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("scenario:delete")),
):
    r = await db.execute(select(Scenario).where(Scenario.id == scenario_id))
    s = r.scalar_one_or_none()
    if not s:
        raise HTTPException(404, "场景不存在")
    await db.delete(s)
    await db.commit()
    return {"message": "删除成功"}
