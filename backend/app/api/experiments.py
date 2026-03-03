"""实验分组 API - 按实验分组任务，查看同一实验下多次 run"""
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update
from pydantic import BaseModel

from app.database import get_db
from app.models import Experiment, Task, User
from app.api.deps import get_current_user, require_permission
from app.services.rbac import get_user_data_scope

router = APIRouter()


class ExperimentCreate(BaseModel):
    name: str
    description: str = ""


class ExperimentUpdate(BaseModel):
    name: str | None = None
    description: str | None = None


@router.get("")
async def list_experiments(
    search: str = Query(""),
    created_by: int = Query(None),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("experiment:list")),
):
    """实验列表；数据范围同任务"""
    q = select(Experiment)
    scope = await get_user_data_scope(db, current)
    if scope == "own":
        q = q.where(Experiment.created_by == current.id)
    if search:
        q = q.where(Experiment.name.contains(search))
    if created_by is not None:
        q = q.where(Experiment.created_by == created_by)
    q = q.order_by(Experiment.updated_at.desc())
    result = await db.execute(q)
    items = result.scalars().all()
    # 每个实验下的任务数
    out = []
    for e in items:
        cnt = await db.scalar(select(func.count()).select_from(Task).where(Task.experiment_id == e.id))
        out.append({
            "id": e.id,
            "name": e.name,
            "description": e.description or "",
            "created_by": e.created_by,
            "created_at": e.created_at.isoformat(),
            "updated_at": e.updated_at.isoformat(),
            "task_count": cnt or 0,
        })
    return out


@router.get("/options")
async def list_experiment_options(
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("experiment:list")),
):
    """下拉用：id, name"""
    scope = await get_user_data_scope(db, current)
    q = select(Experiment.id, Experiment.name).order_by(Experiment.name)
    if scope == "own":
        q = q.where(Experiment.created_by == current.id)
    result = await db.execute(q)
    return [{"id": r[0], "name": r[1]} for r in result.all()]


@router.get("/{experiment_id}")
async def get_experiment(
    experiment_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("experiment:list")),
):
    r = await db.execute(select(Experiment).where(Experiment.id == experiment_id))
    e = r.scalar_one_or_none()
    if not e:
        raise HTTPException(404, "实验不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and e.created_by != current.id:
        raise HTTPException(403, "无权限")
    cnt = await db.scalar(select(func.count()).select_from(Task).where(Task.experiment_id == experiment_id))
    return {
        "id": e.id, "name": e.name, "description": e.description or "",
        "created_by": e.created_by, "created_at": e.created_at.isoformat(), "updated_at": e.updated_at.isoformat(),
        "task_count": cnt or 0,
    }


@router.post("")
async def create_experiment(
    data: ExperimentCreate,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("experiment:create")),
):
    e = Experiment(name=data.name.strip(), description=(data.description or "").strip(), created_by=current.id)
    db.add(e)
    await db.commit()
    await db.refresh(e)
    return {"id": e.id, "name": e.name, "description": e.description, "created_at": e.created_at.isoformat()}


@router.put("/{experiment_id}")
async def update_experiment(
    experiment_id: int,
    data: ExperimentUpdate,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("experiment:create")),
):
    r = await db.execute(select(Experiment).where(Experiment.id == experiment_id))
    e = r.scalar_one_or_none()
    if not e:
        raise HTTPException(404, "实验不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and e.created_by != current.id:
        raise HTTPException(403, "无权限")
    if data.name is not None:
        e.name = data.name.strip()
    if data.description is not None:
        e.description = data.description.strip()
    await db.commit()
    await db.refresh(e)
    return {"id": e.id, "name": e.name, "description": e.description}


@router.delete("/{experiment_id}")
async def delete_experiment(
    experiment_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("experiment:create")),
):
    r = await db.execute(select(Experiment).where(Experiment.id == experiment_id))
    e = r.scalar_one_or_none()
    if not e:
        raise HTTPException(404, "实验不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and e.created_by != current.id:
        raise HTTPException(403, "无权限")
    await db.execute(update(Task).where(Task.experiment_id == experiment_id).values(experiment_id=None))
    await db.delete(e)
    await db.commit()
    return {"message": "已删除"}


@router.get("/{experiment_id}/tasks")
async def list_experiment_tasks(
    experiment_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("experiment:list")),
):
    """该实验下的任务列表（简要）"""
    r = await db.execute(select(Experiment).where(Experiment.id == experiment_id))
    e = r.scalar_one_or_none()
    if not e:
        raise HTTPException(404, "实验不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and e.created_by != current.id:
        raise HTTPException(403, "无权限")
    q = select(Task).where(Task.experiment_id == experiment_id)
    q = q.order_by(Task.created_at.desc())
    result = await db.execute(q)
    tasks = result.scalars().all()
    from app.models import Dataset
    dataset_ids = {t.dataset_id for t in tasks}
    dataset_map = {}
    if dataset_ids:
        ds_r = await db.execute(select(Dataset.id, Dataset.name).where(Dataset.id.in_(dataset_ids)))
        dataset_map = {r[0]: r[1] for r in ds_r.all()}
    items = []
    for t in tasks:
        tc = {}
        try:
            tc = json.loads(t.training_config or "{}")
        except Exception:
            pass
        items.append({
            "id": t.id, "name": t.name, "source_name": t.source_name,
            "dataset_id": t.dataset_id, "dataset_name": dataset_map.get(t.dataset_id, "-"),
            "gpu_count": t.gpu_count, "status": t.status, "progress": t.progress,
            "training_config": tc,
            "created_at": t.created_at.isoformat(),
        })
    return {"experiment": {"id": e.id, "name": e.name}, "items": items}
