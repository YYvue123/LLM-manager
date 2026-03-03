"""任务模板 API - 保存常用配置，一键创建新任务"""
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel

from app.database import get_db
from app.models import TaskTemplate, Task, User, Dataset, BaseModel as BaseModelRecord, FinetunedModel
from app.api.deps import get_current_user, require_permission
from app.services.rbac import get_user_data_scope

router = APIRouter()


class TaskTemplateCreate(BaseModel):
    name: str
    description: str = ""
    config: dict  # source_type, source_id, dataset_id, val_dataset_id, gpu_count, training_config 等


class TaskTemplateUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    config: dict | None = None


def _template_to_dict(t: TaskTemplate) -> dict:
    cfg = {}
    try:
        cfg = json.loads(t.config or "{}")
    except Exception:
        pass
    return {
        "id": t.id,
        "name": t.name,
        "description": t.description or "",
        "config": cfg,
        "created_by": t.created_by,
        "created_at": t.created_at.isoformat(),
        "updated_at": t.updated_at.isoformat(),
    }


@router.get("")
async def list_templates(
    search: str = Query(""),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:list")),
):
    scope = await get_user_data_scope(db, current)
    q = select(TaskTemplate)
    if scope == "own":
        q = q.where(TaskTemplate.created_by == current.id)
    if search:
        q = q.where(TaskTemplate.name.contains(search))
    q = q.order_by(TaskTemplate.updated_at.desc())
    result = await db.execute(q)
    items = result.scalars().all()
    return [_template_to_dict(t) for t in items]


@router.get("/options")
async def list_template_options(
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:create")),
):
    """下拉：id, name"""
    scope = await get_user_data_scope(db, current)
    q = select(TaskTemplate.id, TaskTemplate.name).order_by(TaskTemplate.name)
    if scope == "own":
        q = q.where(TaskTemplate.created_by == current.id)
    result = await db.execute(q)
    return [{"id": r[0], "name": r[1]} for r in result.all()]


@router.get("/{template_id}")
async def get_template(
    template_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:list")),
):
    r = await db.execute(select(TaskTemplate).where(TaskTemplate.id == template_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "模板不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and t.created_by != current.id:
        raise HTTPException(403, "无权限")
    return _template_to_dict(t)


@router.post("")
async def create_template(
    data: TaskTemplateCreate,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:create")),
):
    t = TaskTemplate(
        name=data.name.strip(),
        description=(data.description or "").strip(),
        config=json.dumps(data.config),
        created_by=current.id,
    )
    db.add(t)
    await db.commit()
    await db.refresh(t)
    return _template_to_dict(t)


@router.put("/{template_id}")
async def update_template(
    template_id: int,
    data: TaskTemplateUpdate,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:create")),
):
    r = await db.execute(select(TaskTemplate).where(TaskTemplate.id == template_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "模板不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and t.created_by != current.id:
        raise HTTPException(403, "无权限")
    if data.name is not None:
        t.name = data.name.strip()
    if data.description is not None:
        t.description = data.description.strip()
    if data.config is not None:
        t.config = json.dumps(data.config)
    await db.commit()
    await db.refresh(t)
    return _template_to_dict(t)


@router.delete("/{template_id}")
async def delete_template(
    template_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:create")),
):
    r = await db.execute(select(TaskTemplate).where(TaskTemplate.id == template_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "模板不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and t.created_by != current.id:
        raise HTTPException(403, "无权限")
    await db.delete(t)
    await db.commit()
    return {"message": "已删除"}
