import os
import uuid
import json
import csv
import mimetypes
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, UploadFile, Query, Form, Request
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, asc, desc
from pydantic import BaseModel

from app.database import get_db
from app.models import Dataset, User
from app.api.deps import require_permission
from app.services.rbac import (
    get_user_data_scope,
    dataset_visible_under_data_scope,
    dataset_deletable_under_data_scope,
)
from app.services.audit import log_audit, get_client_ip
from app.services.dataset_lineage import (
    build_lineage_graph,
    quality_label,
    resolve_parent_and_version,
)
from app.config import settings

router = APIRouter()
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

def _dataset_item(d, creator_map=None):
    creator_map = creator_map or {}
    lineage = getattr(d, "lineage", "") or ""
    return {
        "id": d.id, "name": d.name, "description": d.description, "file_size": d.file_size,
        "version": d.version, "sample_count": d.sample_count,
        "parent_id": getattr(d, "parent_id", None),
        "lineage": lineage,
        "quality_status": getattr(d, "quality_status", "") or "draft",
        "quality_label": quality_label(getattr(d, "quality_status", None)),
        "quality_notes": getattr(d, "quality_notes", "") or "",
        "created_at": d.created_at.isoformat(),
        "created_by": getattr(d, "created_by", None),
        "created_by_username": creator_map.get(getattr(d, "created_by", None), "-"),
    }

class DatasetCreate(BaseModel):
    name: str
    description: str = ""


def _parse_sort(sort_by: str, sort_order: str):
    """解析排序字段和方向，返回 SQLAlchemy order_by 子句"""
    col_map = {
        "created_at": Dataset.created_at,
        "name": Dataset.name,
        "file_size": Dataset.file_size,
        "sample_count": Dataset.sample_count,
        "version": Dataset.version,
    }
    col = col_map.get(sort_by, Dataset.created_at)
    return desc(col) if sort_order.lower() == "desc" else asc(col)


@router.get("")
async def list_datasets(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=500),
    search: str = Query("", description="名称或描述关键词"),
    version: str = Query("", description="版本关键词"),
    sample_count_min: int = Query(None, ge=0, description="样本数下限"),
    sample_count_max: int = Query(None, ge=0, description="样本数上限"),
    file_size_min: int = Query(None, ge=0, description="文件大小下限(bytes)"),
    file_size_max: int = Query(None, ge=0, description="文件大小上限(bytes)"),
    created_by: int = Query(None, description="创建人 user_id"),
    created_at_start: str = Query("", description="创建时间起 YYYY-MM-DD"),
    created_at_end: str = Query("", description="创建时间止 YYYY-MM-DD"),
    sort_by: str = Query("created_at", description="排序字段: created_at, name, file_size, sample_count, version"),
    sort_order: str = Query("desc", description="排序方向: asc, desc"),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("dataset:list")),
):
    q = select(Dataset)
    scope = await get_user_data_scope(db, current)
    if scope == "own":
        q = q.where(or_(Dataset.created_by == current.id, Dataset.created_by.is_(None)))
    if search:
        q = q.where(or_(Dataset.name.contains(search), Dataset.description.contains(search)))
    if version:
        q = q.where(Dataset.version.contains(version))
    if sample_count_min is not None:
        q = q.where(Dataset.sample_count >= sample_count_min)
    if sample_count_max is not None:
        q = q.where(Dataset.sample_count <= sample_count_max)
    if file_size_min is not None:
        q = q.where(Dataset.file_size >= file_size_min)
    if file_size_max is not None:
        q = q.where(Dataset.file_size <= file_size_max)
    if created_by is not None:
        q = q.where(Dataset.created_by == created_by)
    if created_at_start:
        q = q.where(Dataset.created_at >= created_at_start)
    if created_at_end:
        end_val = created_at_end + " 23:59:59" if " " not in created_at_end else created_at_end
        q = q.where(Dataset.created_at <= end_val)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.offset((page - 1) * page_size).limit(page_size).order_by(_parse_sort(sort_by, sort_order))
    result = await db.execute(q)
    items = result.scalars().all()
    creator_ids = {getattr(d, "created_by", None) for d in items if getattr(d, "created_by", None)}
    creator_map = {}
    if creator_ids:
        ur = await db.execute(select(User.id, User.username).where(User.id.in_(creator_ids)))
        creator_map = {r[0]: r[1] for r in ur.all()}
    return {
        "items": [_dataset_item(d, creator_map) for d in items],
        "total": total or 0,
    }

def _count_samples(file_path: str, ext: str) -> int:
    """根据文件类型解析并统计真实行数/样本数（不估算）"""
    ext = ext.lower()
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            if ext == ".jsonl":
                return sum(1 for line in f if line.strip())
            elif ext == ".json":
                data = json.load(f)
                return len(data) if isinstance(data, list) else 1
            elif ext == ".csv":
                reader = csv.reader(f)
                next(reader, None)  # 跳过表头
                return sum(1 for _ in reader)
            else:
                # .txt 等：按非空行计数
                return sum(1 for line in f if line.strip())
    except Exception:
        return 0


def _read_preview_samples(file_path: str, limit: int) -> list:
    """从数据集文件中读取前 limit 条样本"""
    ext = Path(file_path).suffix.lower()
    if ext == '.zip':
        from app.services.tinyllava_data import inspect_zip
        return inspect_zip(Path(file_path))[:limit]
    samples = []
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            if ext == ".jsonl":
                for i, line in enumerate(f):
                    if i >= limit:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        samples.append(json.loads(line))
                    except json.JSONDecodeError:
                        samples.append({"raw": line[:200]})
            elif ext == ".json":
                data = json.load(f)
                arr = data if isinstance(data, list) else [data]
                samples = arr[:limit]
            elif ext == ".csv":
                reader = csv.DictReader(f)
                for i, row in enumerate(reader):
                    if i >= limit:
                        break
                    samples.append(dict(row))
            else:
                for i, line in enumerate(f):
                    if i >= limit:
                        break
                    line = line.strip()
                    if line:
                        samples.append({"text": line[:500]})
    except Exception:
        pass
    return samples


@router.get("/{dataset_id}/preview")
async def get_dataset_preview(
    dataset_id: int,
    limit: int = Query(5, ge=1, le=20, description="预览样本数量"),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("dataset:view")),
):
    """获取数据集前几条样本预览"""
    result = await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    d = result.scalar_one_or_none()
    if not d:
        raise HTTPException(404, "数据集不存在")
    scope = await get_user_data_scope(db, current)
    if not dataset_visible_under_data_scope(getattr(d, "created_by", None), current.id, scope):
        raise HTTPException(404, "数据集不存在")
    if not os.path.exists(d.file_path):
        raise HTTPException(404, "文件不存在")
    samples = _read_preview_samples(d.file_path, limit)
    return {"samples": samples}


@router.get("/{dataset_id}/media/{rel_path:path}")
async def get_dataset_media_file(
    dataset_id: int,
    rel_path: str,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("dataset:view")),
):
    """按相对 UPLOAD_DIR 的路径返回数据集关联资源（防路径穿越）。"""
    result = await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    d = result.scalar_one_or_none()
    if not d:
        raise HTTPException(404, "数据集不存在")
    scope = await get_user_data_scope(db, current)
    if not dataset_visible_under_data_scope(getattr(d, "created_by", None), current.id, scope):
        raise HTTPException(404, "数据集不存在")

    rel = (rel_path or "").replace("\\", "/").strip().lstrip("/")
    if not rel or ".." in rel.split("/"):
        raise HTTPException(400, "非法路径")

    base = Path(settings.UPLOAD_DIR).resolve()
    full = (base / rel).resolve()
    try:
        full.relative_to(base)
    except ValueError:
        raise HTTPException(403, "路径越界")
    if not full.is_file():
        raise HTTPException(404, "文件不存在")

    mime, _ = mimetypes.guess_type(str(full))
    return FileResponse(full, media_type=mime or "application/octet-stream")


@router.get("/{dataset_id}")
async def get_dataset(
    dataset_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("dataset:view")),
):
    result = await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    d = result.scalar_one_or_none()
    if not d:
        raise HTTPException(404, "数据集不存在")
    scope = await get_user_data_scope(db, current)
    if not dataset_visible_under_data_scope(getattr(d, "created_by", None), current.id, scope):
        raise HTTPException(404, "数据集不存在")
    creator_name = "-"
    if getattr(d, "created_by", None):
        ur = await db.execute(select(User.username).where(User.id == d.created_by))
        u = ur.scalar_one_or_none()
        if u:
            creator_name = u
    data = _dataset_item(d, {d.created_by: creator_name} if getattr(d, "created_by", None) else {})
    data["file_path"] = d.file_path
    data["lineage_graph"] = await build_lineage_graph(db, d, current_user_id=current.id, scope=scope)
    return data

@router.post("/upload")
async def upload_dataset(
    request: Request,
    file: UploadFile,
    name: str = Form(""),
    description: str = Form(""),
    parent_id: int | None = Form(None),
    version: str = Form(""),
    quality_status: str = Form("draft"),
    quality_notes: str = Form(""),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("dataset:create")),
):
    fname = file.filename or "dataset.jsonl"
    ext = Path(fname).suffix.lower()
    if ext not in ['.jsonl', '.json', '.csv', '.txt', '.zip']:
        raise HTTPException(400, 'Supported formats: .jsonl .json .csv .txt .zip')
    from app.services.tinyllava_data import inspect_zip, MAX_ARCHIVE_BYTES
    import zipfile
    import asyncio
    root = Path(settings.TRAINING_DATA_ROOT if ext == '.zip' else settings.UPLOAD_DIR)
    root.mkdir(parents=True, exist_ok=True)
    path = str(root / f'{uuid.uuid4().hex}{ext}')
    size = 0
    try:
        with open(path, 'xb') as stream:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_ARCHIVE_BYTES:
                    raise ValueError('Upload exceeds 512 MiB')
                stream.write(chunk)
        if ext == '.zip':
            sample_count = len(await asyncio.to_thread(inspect_zip, Path(path)))
        else:
            sample_count = _count_samples(path, ext)
            if sample_count <= 0:
                raise ValueError('No readable samples found')
    except (ValueError, OSError, zipfile.BadZipFile, KeyError) as exc:
        Path(path).unlink(missing_ok=True)
        raise HTTPException(400, str(exc)) from exc

    ds_name = name or fname
    status = (quality_status or "draft").strip() or "draft"
    if status not in {"draft", "reviewed", "production"}:
        status = "draft"
    try:
        parent_pk, next_version, lineage = await resolve_parent_and_version(
            db,
            name=ds_name,
            parent_id=parent_id,
            version=version,
            current_user_id=current.id,
            scope=await get_user_data_scope(db, current),
        )
    except ValueError as exc:
        Path(path).unlink(missing_ok=True)
        raise HTTPException(400, str(exc)) from exc
    ds = Dataset(
        name=ds_name,
        description=description,
        file_path=path,
        file_size=size,
        version=next_version,
        sample_count=sample_count,
        created_by=current.id,
        parent_id=parent_pk,
        lineage=lineage,
        quality_status=status,
        quality_notes=quality_notes or "",
    )
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    await log_audit(db, "dataset", "create", user_id=current.id, username=getattr(current, "username", ""), target_id=ds.id, detail=ds.name, ip=get_client_ip(request))
    await db.commit()
    return {
        "id": ds.id,
        "name": ds.name,
        "file_size": size,
        "version": ds.version,
        "sample_count": sample_count,
        "parent_id": ds.parent_id,
        "lineage": ds.lineage,
        "quality_status": ds.quality_status,
        "quality_label": quality_label(ds.quality_status),
    }

@router.get("/{dataset_id}/download")
async def download_dataset(
    dataset_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("dataset:view")),
):
    result = await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    d = result.scalar_one_or_none()
    if not d:
        raise HTTPException(404, "数据集不存在")
    scope = await get_user_data_scope(db, current)
    if not dataset_visible_under_data_scope(getattr(d, "created_by", None), current.id, scope):
        raise HTTPException(404, "数据集不存在")
    if not os.path.exists(d.file_path):
        raise HTTPException(404, "文件不存在")
    filename = d.name or "dataset"
    ext = Path(d.file_path).suffix
    if not filename.endswith(ext):
        filename += ext
    return FileResponse(d.file_path, filename=filename, media_type="application/octet-stream")


class BatchDeleteBody(BaseModel):
    ids: list[int]


@router.post("/batch-delete")
async def batch_delete_datasets(
    body: BatchDeleteBody,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("dataset:delete")),
):
    """批量删除数据集"""
    if not body.ids:
        raise HTTPException(400, "请选择要删除的数据集")
    scope = await get_user_data_scope(db, current)
    result = await db.execute(select(Dataset).where(Dataset.id.in_(body.ids)))
    items = result.scalars().all()
    deleted = 0
    for d in items:
        if not dataset_deletable_under_data_scope(getattr(d, "created_by", None), current.id, scope):
            continue
        if os.path.exists(d.file_path):
            try:
                os.remove(d.file_path)
            except OSError:
                pass
        await db.delete(d)
        deleted += 1
    await log_audit(db, "dataset", "batch_delete", user_id=current.id, username=getattr(current, "username", ""), detail=f"删除 {deleted} 个, ids={body.ids}", ip=get_client_ip(request))
    await db.commit()
    return {"message": f"已删除 {deleted} 个数据集", "deleted": deleted}


@router.delete("/{dataset_id}")
async def delete_dataset(
    dataset_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("dataset:delete")),
):
    result = await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    d = result.scalar_one_or_none()
    if not d:
        raise HTTPException(404, "数据集不存在")
    scope = await get_user_data_scope(db, current)
    if not dataset_deletable_under_data_scope(getattr(d, "created_by", None), current.id, scope):
        raise HTTPException(403, "无权限删除")
    if os.path.exists(d.file_path):
        os.remove(d.file_path)
    name = d.name
    await db.delete(d)
    await log_audit(db, "dataset", "delete", user_id=current.id, username=getattr(current, "username", ""), target_id=dataset_id, detail=name, ip=get_client_ip(request))
    await db.commit()
    return {"message": "删除成功"}
