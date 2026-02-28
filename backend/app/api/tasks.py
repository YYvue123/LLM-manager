import json
import re
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update
from pydantic import BaseModel, field_validator

from app.database import get_db, async_session
from app.models import Task, FinetunedModel, BaseModel as BaseModelRecord
from app.api.deps import get_current_user, require_permission
from app.services.rbac import get_user_data_scope
from app.models import User
from app.services.training_simulator import TrainingSimulator

router = APIRouter()


class TaskCreate(BaseModel):
    name: str
    source_type: str  # "base" | "finetuned"
    source_id: int  # base_model_id 或 parent_model_id
    dataset_id: int
    gpu_count: int = 1

    @field_validator("source_id", "dataset_id", "gpu_count", mode="before")
    @classmethod
    def coerce_int(cls, v):
        if isinstance(v, str) and v.isdigit():
            return int(v)
        return v


def _next_version(parent_version: str) -> str:
    """父版本 +0.1，如 v1.2 -> v1.3"""
    m = re.match(r"v?(\d+)\.(\d+)", parent_version or "v1.0")
    if m:
        major, minor = int(m.group(1)), int(m.group(2))
        return f"v{major}.{minor + 1}"
    return "v1.1"


async def _update_task_callback(task_id: int, data: dict):
    async with async_session() as db:
        await db.execute(update(Task).where(Task.id == task_id).values(**data))
        if data.get("status") == "completed":
            result = await db.execute(select(Task).where(Task.id == task_id))
            t = result.scalar_one()
            # 计算版本和 lineage
            version = "v1.0"
            root_base_name = ""
            lineage = ""
            if t.base_model_id:
                # 来自基础模型 -> v1.0
                br = await db.execute(select(BaseModelRecord).where(BaseModelRecord.id == t.base_model_id))
                base = br.scalar_one_or_none()
                root_base_name = base.name if base else t.source_name
                lineage = f"{root_base_name} -> {t.name}-{version}"
            else:
                # 来自微调模型 -> version +0.1
                mr = await db.execute(select(FinetunedModel).where(FinetunedModel.id == t.parent_model_id))
                parent = mr.scalar_one_or_none()
                if parent:
                    version = _next_version(parent.version)
                    root_base_name = parent.root_base_name
                    lineage = f"{parent.lineage} -> {t.name}-{version}"
                else:
                    version = "v1.1"
                    root_base_name = t.source_name or ""
                    lineage = f"{t.source_name} -> {t.name}-{version}"
            model = FinetunedModel(
                name=f"{t.name}-ft",
                parent_base_id=t.base_model_id,
                parent_model_id=t.parent_model_id,
                root_base_name=root_base_name,
                version=version,
                size_gb=7.0,
                lineage=lineage,
                task_id=task_id,
                created_by=getattr(t, "created_by", None),
            )
            db.add(model)
            await db.flush()
            await db.execute(update(Task).where(Task.id == task_id).values(created_model_id=model.id))
        await db.commit()


@router.get("")
async def list_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    status: str = Query(""),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:list")),
):
    q = select(Task)
    scope = await get_user_data_scope(db, current)
    if scope == "own":
        q = q.where(Task.created_by == current.id)
    if status:
        q = q.where(Task.status == status)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.offset((page - 1) * page_size).limit(page_size).order_by(Task.created_at.desc())
    result = await db.execute(q)
    items = result.scalars().all()
    creator_ids = {getattr(t, "created_by", None) for t in items if getattr(t, "created_by", None)}
    creator_map = {}
    if creator_ids:
        ur = await db.execute(select(User.id, User.username).where(User.id.in_(creator_ids)))
        creator_map = {r[0]: r[1] for r in ur.all()}
    return {
        "items": [
            {
                "id": t.id, "name": t.name, "source_name": t.source_name,
                "base_model_id": t.base_model_id, "parent_model_id": t.parent_model_id,
                "gpu_count": t.gpu_count, "status": t.status, "progress": t.progress,
                "created_model_id": t.created_model_id,
                "created_at": t.created_at.isoformat(),
                "created_by": getattr(t, "created_by", None),
                "created_by_username": creator_map.get(getattr(t, "created_by", None), "-"),
            }
            for t in items
        ],
        "total": total or 0,
    }


@router.get("/{task_id}")
async def get_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:view")),
):
    result = await db.execute(select(Task).where(Task.id == task_id))
    t = result.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(404, "任务不存在")
    loss_history = []
    try:
        loss_history = json.loads(t.loss_history or "[]")
    except Exception:
        pass
    creator_name = "-"
    if getattr(t, "created_by", None):
        ur = await db.execute(select(User.username).where(User.id == t.created_by))
        u = ur.scalar_one_or_none()
        if u:
            creator_name = u[0]
    return {
        "id": t.id, "name": t.name, "source_name": t.source_name,
        "base_model_id": t.base_model_id, "parent_model_id": t.parent_model_id,
        "gpu_count": t.gpu_count, "status": t.status, "progress": t.progress,
        "loss_history": loss_history, "logs": t.logs or "", "error_message": t.error_message,
        "created_model_id": t.created_model_id,
        "created_at": t.created_at.isoformat(),
        "created_by": getattr(t, "created_by", None),
        "created_by_username": creator_name,
    }


@router.post("")
async def create_task(
    data: TaskCreate,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:create")),
):
    if data.source_type not in ("base", "finetuned"):
        raise HTTPException(400, "source_type 必须为 base 或 finetuned")
    source_name = ""
    if data.source_type == "base":
        r = await db.execute(select(BaseModelRecord).where(BaseModelRecord.id == data.source_id))
        b = r.scalar_one_or_none()
        if not b:
            raise HTTPException(404, "基础模型不存在")
        source_name = b.name
    else:
        r = await db.execute(select(FinetunedModel).where(FinetunedModel.id == data.source_id))
        m = r.scalar_one_or_none()
        if not m:
            raise HTTPException(404, "微调模型不存在")
        source_name = f"{m.name} ({m.version})"
    task = Task(
        name=data.name,
        base_model_id=data.source_id if data.source_type == "base" else None,
        parent_model_id=data.source_id if data.source_type == "finetuned" else None,
        source_name=source_name,
        dataset_id=data.dataset_id,
        gpu_count=data.gpu_count,
        created_by=current.id,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    task_id = task.id
    TrainingSimulator.start_task(task_id, _update_task_callback)
    return {"id": task_id, "name": task.name, "status": "pending"}


@router.post("/{task_id}/stop")
async def stop_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:stop")),
):
    result = await db.execute(select(Task).where(Task.id == task_id))
    t = result.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    if t.status != "running":
        raise HTTPException(400, "只能停止运行中的任务")
    TrainingSimulator.stop_task(task_id)
    return {"message": "已发送停止请求"}


@router.delete("/{task_id}")
async def delete_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:delete")),
):
    result = await db.execute(select(Task).where(Task.id == task_id))
    t = result.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    if t.status not in ("pending", "failed"):
        raise HTTPException(400, "只能删除 pending 或 failed 状态的任务")
    await db.delete(t)
    await db.commit()
    return {"message": "删除成功"}
