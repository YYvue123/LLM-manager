"""能力分类管理 API - 多层级模型能力映射（Taxonomy）"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, asc
from pydantic import BaseModel as PydanticBase

from app.database import get_db
from app.models import Capability
from app.api.deps import require_permission
from app.models import User

router = APIRouter()


class CapabilityCreate(PydanticBase):
    code: str
    name: str
    description: str = ""
    parent_id: int | None = None
    sort_order: int = 0


class CapabilityUpdate(PydanticBase):
    code: str | None = None
    name: str | None = None
    description: str | None = None
    parent_id: int | None = None
    sort_order: int | None = None


@router.get("")
async def list_capabilities(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("capability:list")),
):
    """能力列表（按 sort_order）"""
    r = await db.execute(select(Capability).order_by(asc(Capability.sort_order), asc(Capability.id)))
    items = r.scalars().all()
    return [{"id": c.id, "code": c.code, "name": c.name, "description": c.description or "", "parent_id": c.parent_id, "sort_order": c.sort_order} for c in items]


@router.get("/options")
async def list_capability_options(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("capability:list")),
):
    """下拉选项：code + name"""
    r = await db.execute(select(Capability).order_by(asc(Capability.sort_order)))
    items = r.scalars().all()
    return [{"code": c.code, "name": c.name} for c in items]


@router.get("/{capability_id}")
async def get_capability(
    capability_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("capability:view")),
):
    r = await db.execute(select(Capability).where(Capability.id == capability_id))
    c = r.scalar_one_or_none()
    if not c:
        raise HTTPException(404, "能力不存在")
    return {"id": c.id, "code": c.code, "name": c.name, "description": c.description or "", "parent_id": c.parent_id, "sort_order": c.sort_order}


@router.post("")
async def create_capability(
    data: CapabilityCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("capability:create")),
):
    r = await db.execute(select(Capability).where(Capability.code == data.code))
    if r.scalar_one_or_none():
        raise HTTPException(400, "能力 code 已存在")
    c = Capability(code=data.code, name=data.name, description=data.description, parent_id=data.parent_id, sort_order=data.sort_order)
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return {"id": c.id, "code": c.code, "name": c.name}


@router.put("/{capability_id}")
async def update_capability(
    capability_id: int,
    data: CapabilityUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("capability:edit")),
):
    r = await db.execute(select(Capability).where(Capability.id == capability_id))
    c = r.scalar_one_or_none()
    if not c:
        raise HTTPException(404, "能力不存在")
    if data.code is not None:
        r2 = await db.execute(select(Capability).where(Capability.code == data.code, Capability.id != capability_id))
        if r2.scalar_one_or_none():
            raise HTTPException(400, "能力 code 已存在")
        c.code = data.code
    if data.name is not None:
        c.name = data.name
    if data.description is not None:
        c.description = data.description
    if data.parent_id is not None:
        c.parent_id = data.parent_id
    if data.sort_order is not None:
        c.sort_order = data.sort_order
    await db.commit()
    return {"message": "更新成功"}


@router.delete("/{capability_id}")
async def delete_capability(
    capability_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("capability:delete")),
):
    r = await db.execute(select(Capability).where(Capability.id == capability_id))
    c = r.scalar_one_or_none()
    if not c:
        raise HTTPException(404, "能力不存在")
    await db.delete(c)
    await db.commit()
    return {"message": "删除成功"}
