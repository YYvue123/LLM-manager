"""微调模型管理 API"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
import uuid

from app.database import get_db
from app.models import FinetunedModel
from app.api.deps import get_current_user
from app.models import User

router = APIRouter()


@router.get("")
async def list_models(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    search: str = Query(""),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = select(FinetunedModel)
    if search:
        q = q.where(
            or_(
                FinetunedModel.name.contains(search),
                FinetunedModel.root_base_name.contains(search),
                FinetunedModel.lineage.contains(search),
            )
        )
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.offset((page - 1) * page_size).limit(page_size).order_by(FinetunedModel.created_at.desc())
    result = await db.execute(q)
    items = result.scalars().all()
    return {
        "items": [
            {
                "id": m.id,
                "name": m.name,
                "root_base_name": m.root_base_name,
                "version": m.version,
                "size_gb": m.size_gb,
                "lineage": m.lineage,
                "deployed": bool(m.deployed),
                "endpoint": m.endpoint,
                "created_at": m.created_at.isoformat(),
            }
            for m in items
        ],
        "total": total or 0,
    }


@router.get("/options")
async def list_all_models(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """获取全部微调模型（用于下拉选择，继续微调用）"""
    result = await db.execute(select(FinetunedModel).order_by(FinetunedModel.created_at.desc()))
    items = result.scalars().all()
    return [{"id": m.id, "name": m.name, "version": m.version, "lineage": m.lineage} for m in items]


@router.get("/{model_id}")
async def get_model(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    return {
        "id": m.id,
        "name": m.name,
        "root_base_name": m.root_base_name,
        "version": m.version,
        "size_gb": m.size_gb,
        "lineage": m.lineage,
        "deployed": bool(m.deployed),
        "endpoint": m.endpoint,
        "path": m.path,
        "parent_base_id": m.parent_base_id,
        "parent_model_id": m.parent_model_id,
        "created_at": m.created_at.isoformat(),
    }


@router.post("/{model_id}/deploy")
async def deploy_model(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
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
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    m.deployed = 0
    m.endpoint = ""
    await db.commit()
    return {"message": "已停止部署"}


@router.delete("/{model_id}")
async def delete_model(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    await db.delete(m)
    await db.commit()
    return {"message": "删除成功"}
