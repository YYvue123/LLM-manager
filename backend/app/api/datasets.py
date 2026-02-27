import os
import uuid
from fastapi import APIRouter, Depends, HTTPException, UploadFile, Query, Form
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from pydantic import BaseModel

from app.database import get_db
from app.models import Dataset
from app.api.deps import get_current_user
from app.models import User
from app.config import settings

router = APIRouter()

os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

class DatasetCreate(BaseModel):
    name: str
    description: str = ""

@router.get("")
async def list_datasets(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    search: str = Query(""),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user)
):
    q = select(Dataset)
    if search:
        q = q.where(or_(Dataset.name.contains(search), Dataset.description.contains(search)))
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.offset((page - 1) * page_size).limit(page_size).order_by(Dataset.created_at.desc())
    result = await db.execute(q)
    items = result.scalars().all()
    return {
        "items": [{"id": d.id, "name": d.name, "description": d.description, "file_size": d.file_size, "version": d.version, "sample_count": d.sample_count, "created_at": d.created_at.isoformat()} for d in items],
        "total": total or 0
    }

@router.get("/{dataset_id}")
async def get_dataset(
    dataset_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user)
):
    result = await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    d = result.scalar_one_or_none()
    if not d:
        raise HTTPException(404, "数据集不存在")
    return {"id": d.id, "name": d.name, "description": d.description, "file_size": d.file_size, "version": d.version, "sample_count": d.sample_count, "file_path": d.file_path, "created_at": d.created_at.isoformat()}

@router.post("/upload")
async def upload_dataset(
    file: UploadFile,
    name: str = Form(""),
    description: str = Form(""),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user)
):
    fname = file.filename or "dataset.jsonl"
    ext = os.path.splitext(fname)[1]
    if ext not in [".jsonl", ".json", ".csv", ".txt"]:
        raise HTTPException(400, "仅支持 .jsonl .json .csv .txt 格式")
    
    path = os.path.join(settings.UPLOAD_DIR, f"{uuid.uuid4().hex}{ext}")
    content = await file.read()
    with open(path, "wb") as f:
        f.write(content)
    size = len(content)
    # 模拟样本数
    sample_count = min(10000, max(100, size // 200))
    
    ds = Dataset(
        name=name or fname,
        description=description,
        file_path=path,
        file_size=size,
        version="v1.0",
        sample_count=sample_count
    )
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    return {"id": ds.id, "name": ds.name, "file_size": size, "version": ds.version, "sample_count": sample_count}

@router.delete("/{dataset_id}")
async def delete_dataset(
    dataset_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user)
):
    result = await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    d = result.scalar_one_or_none()
    if not d:
        raise HTTPException(404, "数据集不存在")
    if os.path.exists(d.file_path):
        os.remove(d.file_path)
    await db.delete(d)
    await db.commit()
    return {"message": "删除成功"}
