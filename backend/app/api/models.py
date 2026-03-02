"""微调模型管理 API"""
import json
import os
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, asc, desc
import uuid

from app.config import settings
from app.database import get_db
from app.models import FinetunedModel, Task, User
from app.api.deps import get_current_user, require_permission
from app.services.rbac import get_user_data_scope
from app.models import User

router = APIRouter()


def _parse_model_sort(sort_by: str, sort_order: str):
    col_map = {"created_at": FinetunedModel.created_at, "name": FinetunedModel.name, "version": FinetunedModel.version, "size_gb": FinetunedModel.size_gb, "deployed": FinetunedModel.deployed, "root_base_name": FinetunedModel.root_base_name}
    col = col_map.get(sort_by, FinetunedModel.created_at)
    return desc(col) if sort_order.lower() == "desc" else asc(col)


@router.get("")
async def list_models(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    search: str = Query(""),
    deployed: str = Query("", description="部署状态: true, false"),
    created_by: int = Query(None, description="创建人 user_id"),
    created_at_start: str = Query("", description="创建时间起 YYYY-MM-DD"),
    created_at_end: str = Query("", description="创建时间止 YYYY-MM-DD"),
    sort_by: str = Query("created_at", description="created_at, name, version, size_gb, deployed, root_base_name"),
    sort_order: str = Query("desc", description="asc, desc"),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:list")),
):
    q = select(FinetunedModel)
    scope = await get_user_data_scope(db, current)
    if scope == "own":
        q = q.where(FinetunedModel.created_by == current.id)
    if search:
        q = q.where(
            or_(
                FinetunedModel.name.contains(search),
                FinetunedModel.root_base_name.contains(search),
                FinetunedModel.lineage.contains(search),
            )
        )
    if deployed == "true":
        q = q.where(FinetunedModel.deployed == True)
    elif deployed == "false":
        q = q.where(FinetunedModel.deployed == False)
    if created_by is not None:
        q = q.where(FinetunedModel.created_by == created_by)
    if created_at_start:
        q = q.where(FinetunedModel.created_at >= created_at_start)
    if created_at_end:
        end_val = created_at_end + " 23:59:59" if " " not in created_at_end else created_at_end
        q = q.where(FinetunedModel.created_at <= end_val)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.offset((page - 1) * page_size).limit(page_size).order_by(_parse_model_sort(sort_by, sort_order))
    result = await db.execute(q)
    items = result.scalars().all()
    creator_ids = {getattr(m, "created_by", None) for m in items if getattr(m, "created_by", None)}
    creator_map = {}
    if creator_ids:
        ur = await db.execute(select(User.id, User.username).where(User.id.in_(creator_ids)))
        creator_map = {r[0]: r[1] for r in ur.all()}
    return {
        "items": [
            {
                "id": m.id, "name": m.name, "root_base_name": m.root_base_name,
                "version": m.version, "size_gb": m.size_gb, "lineage": m.lineage,
                "deployed": bool(m.deployed), "endpoint": m.endpoint,
                "created_at": m.created_at.isoformat(),
                "created_by": getattr(m, "created_by", None),
                "created_by_username": creator_map.get(getattr(m, "created_by", None), "-"),
            }
            for m in items
        ],
        "total": total or 0,
    }


@router.get("/options")
async def list_all_models(
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:list")),
):
    """获取全部微调模型（用于下拉选择，继续微调用）"""
    q = select(FinetunedModel)
    scope = await get_user_data_scope(db, current)
    if scope == "own":
        q = q.where(FinetunedModel.created_by == current.id)
    q = q.order_by(FinetunedModel.created_at.desc())
    result = await db.execute(q)
    items = result.scalars().all()
    return [{"id": m.id, "name": m.name, "version": m.version, "lineage": m.lineage, "size_gb": m.size_gb} for m in items]


@router.get("/{model_id}")
async def get_model(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:view")),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(404, "微调模型不存在")
    loss_history = []
    mlflow_metrics = {}
    if m.task_id:
        tr = await db.execute(select(Task).where(Task.id == m.task_id))
        t = tr.scalar_one_or_none()
        if t and t.loss_history:
            try:
                loss_history = json.loads(t.loss_history)
            except Exception:
                pass
        if getattr(m, "mlflow_metrics", None):
            try:
                mlflow_metrics = json.loads(m.mlflow_metrics)
            except Exception:
                pass
        elif t and getattr(t, "mlflow_metrics", None):
            try:
                mlflow_metrics = json.loads(t.mlflow_metrics)
            except Exception:
                pass
    creator_name = "-"
    if getattr(m, "created_by", None):
        ur = await db.execute(select(User.username).where(User.id == m.created_by))
        u = ur.scalar_one_or_none()
        if u:
            creator_name = u[0]
    training_config = {}
    try:
        training_config = json.loads(getattr(m, "training_config", None) or "{}")
    except Exception:
        pass
    return {
        "id": m.id, "name": m.name, "root_base_name": m.root_base_name,
        "version": m.version, "size_gb": m.size_gb, "lineage": m.lineage,
        "deployed": bool(m.deployed), "endpoint": m.endpoint, "path": m.path,
        "parent_base_id": m.parent_base_id, "parent_model_id": m.parent_model_id,
        "task_id": m.task_id, "loss_history": loss_history,
        "mlflow_metrics": mlflow_metrics,
        "training_config": training_config,
        "created_at": m.created_at.isoformat(),
        "created_by": getattr(m, "created_by", None),
        "created_by_username": creator_name,
    }


def _get_model_dir(m) -> str | None:
    """获取模型文件目录的绝对路径，不存在返回 None"""
    if not m.path:
        if m.task_id:
            return os.path.abspath(os.path.join(settings.MODELS_DIR, f"task_{m.task_id}"))
        return None
    p = os.path.abspath(m.path) if os.path.isabs(m.path) else os.path.abspath(os.path.join(settings.MODELS_DIR, os.path.basename(m.path)))
    return p if os.path.isdir(p) else None


@router.get("/{model_id}/files")
async def list_model_files(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:view")),
):
    """列出模型目录下的可下载文件"""
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(404, "微调模型不存在")
    model_dir = _get_model_dir(m)
    if not model_dir:
        return {"files": []}
    allowed = ("adapter_config.json", "adapter_model.safetensors", "README.md")
    files = []
    for f in allowed:
        fp = os.path.join(model_dir, f)
        if os.path.isfile(fp):
            files.append({"name": f, "size": os.path.getsize(fp)})
    return {"files": files}


@router.get("/{model_id}/download")
async def download_model_file(
    model_id: int,
    file: str = Query(..., description="文件名，如 adapter_config.json"),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:view")),
):
    """下载模型目录下的指定文件"""
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(404, "微调模型不存在")
    allowed = ("adapter_config.json", "adapter_model.safetensors", "README.md")
    if file not in allowed:
        raise HTTPException(400, f"仅支持下载: {', '.join(allowed)}")
    model_dir = _get_model_dir(m)
    if not model_dir:
        raise HTTPException(404, "模型文件目录不存在")
    fp = os.path.join(model_dir, file)
    if not os.path.isfile(fp):
        raise HTTPException(404, f"文件 {file} 不存在")
    return FileResponse(fp, filename=f"{m.name}-{m.version}-{file}".replace(" ", "-"))


@router.post("/{model_id}/deploy")
async def deploy_model(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:deploy")),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    if m.deployed:
        raise HTTPException(400, "模型已部署")
    endpoint = f"http://localhost:8000/v1/models/{m.name.replace(' ', '-')}-{uuid.uuid4().hex[:8]}"
    m.deployed = 1
    m.endpoint = endpoint
    await db.commit()
    return {"endpoint": endpoint}


@router.post("/{model_id}/undeploy")
async def undeploy_model(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:undeploy")),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    m.deployed = 0
    m.endpoint = ""
    await db.commit()
    return {"message": "已停止部署"}


@router.delete("/{model_id}")
async def delete_model(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:delete")),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    await db.delete(m)
    await db.commit()
    return {"message": "删除成功"}
