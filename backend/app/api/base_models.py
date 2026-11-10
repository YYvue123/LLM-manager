"""基础模型管理 API - 基础模型为平台资源，data_scope 不过滤"""
import json
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, asc, desc
from pydantic import BaseModel as PydanticBase

from app.database import get_db
from app.models import BaseModel as BaseModelRecord, User
from app.api.deps import get_current_user, require_permission
from app.services.rbac import get_user_data_scope
from app.services.audit import log_audit, get_client_ip
from app.models import User
from app.services.real_model_env import scan_base_model_candidates

router = APIRouter()


def _parse_json_list(s: str | None) -> list:
    if not s:
        return []
    try:
        out = json.loads(s)
        return out if isinstance(out, list) else []
    except Exception:
        return []


class BaseModelCreate(PydanticBase):
    name: str
    source_path: str = ""
    version: str = "v1.0"
    size_gb: float = 7.0
    description: str = ""
    vram_gb: float | None = None
    quantization_type: str = ""  # none, awq, gptq
    hardware_type: str = "nvidia"  # nvidia, ascend
    capability_tags: list[str] = []  # 能力 code 列表
    scenario_tags: list[str] = []  # 场景 code 列表
    serving_name: str = ""


def _parse_base_sort(sort_by: str, sort_order: str):
    col_map = {"created_at": BaseModelRecord.created_at, "name": BaseModelRecord.name, "version": BaseModelRecord.version, "size_gb": BaseModelRecord.size_gb}
    col = col_map.get(sort_by, BaseModelRecord.created_at)
    return desc(col) if sort_order.lower() == "desc" else asc(col)


@router.get("")
async def list_base_models(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=500),
    search: str = Query(""),
    version_filter: str = Query("", alias="version", description="版本筛选"),
    created_by: int = Query(None, description="创建人 user_id"),
    created_at_start: str = Query("", description="创建时间起 YYYY-MM-DD"),
    created_at_end: str = Query("", description="创建时间止 YYYY-MM-DD"),
    sort_by: str = Query("created_at", description="created_at, name, version, size_gb"),
    sort_order: str = Query("desc", description="asc, desc"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("base_model:list")),
):
    q = select(BaseModelRecord)
    if search:
        q = q.where(or_(BaseModelRecord.name.contains(search), BaseModelRecord.description.contains(search), BaseModelRecord.source_path.contains(search)))
    if version_filter:
        q = q.where(BaseModelRecord.version.contains(version_filter))
    if created_by is not None:
        q = q.where(BaseModelRecord.created_by == created_by)
    if created_at_start:
        q = q.where(BaseModelRecord.created_at >= created_at_start)
    if created_at_end:
        end_val = created_at_end + " 23:59:59" if " " not in created_at_end else created_at_end
        q = q.where(BaseModelRecord.created_at <= end_val)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.offset((page - 1) * page_size).limit(page_size).order_by(_parse_base_sort(sort_by, sort_order))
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
                "id": m.id, "name": m.name, "source_path": m.source_path, "version": m.version,
                "size_gb": m.size_gb, "description": m.description,
                "vram_gb": getattr(m, "vram_gb", None),
                "quantization_type": getattr(m, "quantization_type", "") or "",
                "hardware_type": getattr(m, "hardware_type", "nvidia") or "nvidia",
                "capability_tags": _parse_json_list(getattr(m, "capability_tags", None)),
                "scenario_tags": _parse_json_list(getattr(m, "scenario_tags", None)),
                "serving_name": getattr(m, "serving_name", "") or "",
                "created_at": m.created_at.isoformat(),
                "created_by": getattr(m, "created_by", None),
                "created_by_username": creator_map.get(getattr(m, "created_by", None), "-"),
            }
            for m in items
        ],
        "total": total or 0,
    }


@router.get("/options")
async def list_all_base_models(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("base_model:list")),
):
    """获取全部基础模型（用于下拉选择）"""
    result = await db.execute(select(BaseModelRecord).order_by(BaseModelRecord.name))
    items = result.scalars().all()
    return [
        {"id": m.id, "name": m.name, "version": m.version, "size_gb": m.size_gb,
         "hardware_type": m.hardware_type or "nvidia"}
        for m in items
    ]


@router.get("/scan-candidates")
async def list_scan_candidates(
    _: User = Depends(require_permission("base_model:create")),
):
    try:
        return {"items": scan_base_model_candidates()}
    except Exception as exc:
        raise HTTPException(500, f"扫描真实模型失败：{exc}") from exc


@router.get("/{model_id}")
async def get_base_model(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("base_model:view")),
):
    result = await db.execute(select(BaseModelRecord).where(BaseModelRecord.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "基础模型不存在")
    creator_name = "-"
    if getattr(m, "created_by", None):
        ur = await db.execute(select(User.username).where(User.id == m.created_by))
        u = ur.scalar_one_or_none()
        if u:
            creator_name = u
    return {
        "id": m.id, "name": m.name, "source_path": m.source_path, "version": m.version,
        "size_gb": m.size_gb, "description": m.description,
        "vram_gb": getattr(m, "vram_gb", None),
        "quantization_type": getattr(m, "quantization_type", "") or "",
        "hardware_type": getattr(m, "hardware_type", "nvidia") or "nvidia",
        "capability_tags": _parse_json_list(getattr(m, "capability_tags", None)),
        "scenario_tags": _parse_json_list(getattr(m, "scenario_tags", None)),
        "serving_name": getattr(m, "serving_name", "") or "",
        "created_at": m.created_at.isoformat(),
        "created_by": getattr(m, "created_by", None),
        "created_by_username": creator_name,
    }


@router.post("")
async def create_base_model(
    data: BaseModelCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("base_model:create")),
):
    candidates = scan_base_model_candidates()
    matched = next(
        (
            item for item in candidates
            if item.get("name") == data.name
            or item.get("serving_name") == data.name
            or item.get("display_name") == data.name
            or (data.source_path and item.get("source_path") == data.source_path)
        ),
        None,
    )
    if data.source_path:
        tighter = next(
            (item for item in candidates if item.get("name") == data.name and item.get("source_path") == data.source_path),
            None,
        )
        if tighter:
            matched = tighter
    if not matched:
        raise HTTPException(400, "只能添加真实环境中已存在的模型，请先扫描后选择")
    result = await db.execute(select(BaseModelRecord).where(BaseModelRecord.name == data.name))
    if result.scalar_one_or_none():
        raise HTTPException(400, "基础模型名称已存在")
    m = BaseModelRecord(
        name=matched["name"],
        source_path=matched["source_path"],
        version=data.version or matched["version"],
        size_gb=data.size_gb or matched["size_gb"],
        description=data.description or matched["description"],
        created_by=current.id,
        vram_gb=data.vram_gb if data.vram_gb is not None else matched.get("vram_gb"),
        quantization_type=data.quantization_type or matched.get("quantization_type") or "",
        hardware_type=data.hardware_type or matched.get("hardware_type") or "nvidia",
        capability_tags=json.dumps(data.capability_tags if isinstance(data.capability_tags, list) else []),
        scenario_tags=json.dumps(data.scenario_tags if isinstance(data.scenario_tags, list) else []),
        serving_name=data.serving_name or matched.get("serving_name") or "",
        deploy_config_json=json.dumps(matched.get("deploy_config") or {}),
    )
    db.add(m)
    await db.commit()
    await db.refresh(m)
    await log_audit(db, "base_model", "create", user_id=current.id, username=getattr(current, "username", ""), target_id=m.id, detail=m.name, ip=get_client_ip(request))
    await db.commit()
    return {"id": m.id, "name": m.name, "version": m.version}


@router.put("/{model_id}")
async def update_base_model(
    model_id: int,
    data: BaseModelCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("base_model:edit")),
):
    result = await db.execute(select(BaseModelRecord).where(BaseModelRecord.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "基础模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    m.name = data.name
    m.source_path = data.source_path
    m.version = data.version
    m.size_gb = data.size_gb
    m.description = data.description
    m.vram_gb = data.vram_gb
    m.quantization_type = data.quantization_type or ""
    m.hardware_type = data.hardware_type or "nvidia"
    m.capability_tags = json.dumps(data.capability_tags if isinstance(data.capability_tags, list) else [])
    m.scenario_tags = json.dumps(data.scenario_tags if isinstance(data.scenario_tags, list) else [])
    if data.serving_name:
        m.serving_name = data.serving_name
    await db.commit()
    await log_audit(db, "base_model", "update", user_id=current.id, username=getattr(current, "username", ""), target_id=model_id, detail=m.name, ip=get_client_ip(request))
    await db.commit()
    return {"message": "更新成功"}


@router.delete("/{model_id}")
async def delete_base_model(
    model_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("base_model:delete")),
):
    result = await db.execute(select(BaseModelRecord).where(BaseModelRecord.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "基础模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    name = m.name
    await db.delete(m)
    await log_audit(db, "base_model", "delete", user_id=current.id, username=getattr(current, "username", ""), target_id=model_id, detail=name, ip=get_client_ip(request))
    await db.commit()
    return {"message": "删除成功"}
