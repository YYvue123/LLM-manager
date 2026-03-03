"""算力节点 API - CRUD、节点当前设备状态（真实或 Mock）"""
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from pydantic import BaseModel as PydanticBase

from app.database import get_db
from app.models import ComputeNode, User
from app.api.deps import require_permission
from app.services.device_info import get_device_info

router = APIRouter()


def _parse_labels(s: str | None) -> list[str]:
    if not s:
        return []
    try:
        out = json.loads(s)
        return [str(x) for x in out] if isinstance(out, list) else []
    except Exception:
        return []


class ComputeNodeCreate(PydanticBase):
    name: str
    host: str = ""
    port: int = 0
    vendor: str = "nvidia"
    device_count: int = 1
    labels: list[str] = []
    status: str = "online"
    capacity: dict | None = None


class ComputeNodeUpdate(PydanticBase):
    name: str | None = None
    host: str | None = None
    port: int | None = None
    vendor: str | None = None
    device_count: int | None = None
    labels: list[str] | None = None
    status: str | None = None
    capacity: dict | None = None


@router.get("")
async def list_compute_nodes(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str = Query("", description="online | offline | maintenance"),
    vendor: str = Query("", description="nvidia | ascend"),
    search: str = Query(""),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("compute_node:list")),
):
    q = select(ComputeNode)
    if status:
        q = q.where(ComputeNode.status == status)
    if vendor:
        q = q.where(ComputeNode.vendor == vendor)
    if search:
        q = q.where(or_(ComputeNode.name.contains(search), ComputeNode.host.contains(search)))
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.order_by(ComputeNode.id.desc()).offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(q)
    items = result.scalars().all()
    return {
        "items": [
            {
                "id": n.id,
                "name": n.name,
                "host": n.host or "",
                "port": n.port or 0,
                "vendor": n.vendor or "nvidia",
                "device_count": n.device_count or 0,
                "labels": _parse_labels(n.labels),
                "status": n.status or "offline",
                "capacity": json.loads(n.capacity or "{}") if n.capacity else {},
                "last_heartbeat_at": n.last_heartbeat_at.isoformat() if n.last_heartbeat_at else None,
                "created_at": n.created_at.isoformat(),
            }
            for n in items
        ],
        "total": total or 0,
    }


@router.get("/options")
async def list_compute_node_options(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("compute_node:list")),
):
    """下拉选项：仅在线节点"""
    result = await db.execute(
        select(ComputeNode).where(ComputeNode.status == "online").order_by(ComputeNode.name)
    )
    nodes = result.scalars().all()
    return [{"id": n.id, "name": n.name, "vendor": n.vendor, "device_count": n.device_count} for n in nodes]


@router.get("/{node_id}")
async def get_compute_node(
    node_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("compute_node:view")),
):
    result = await db.execute(select(ComputeNode).where(ComputeNode.id == node_id))
    n = result.scalar_one_or_none()
    if not n:
        raise HTTPException(404, "算力节点不存在")
    return {
        "id": n.id,
        "name": n.name,
        "host": n.host or "",
        "port": n.port or 0,
        "vendor": n.vendor or "nvidia",
        "device_count": n.device_count or 0,
        "labels": _parse_labels(n.labels),
        "status": n.status or "offline",
        "capacity": json.loads(n.capacity or "{}") if n.capacity else {},
        "last_heartbeat_at": n.last_heartbeat_at.isoformat() if n.last_heartbeat_at else None,
        "created_at": n.created_at.isoformat(),
        "updated_at": n.updated_at.isoformat(),
    }


@router.get("/{node_id}/stats")
async def get_compute_node_stats(
    node_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("compute_node:view")),
):
    """
    节点当前设备状态。本机节点则实时采集（nvidia/昇腾），无真实硬件时自动返回 Mock；
    远程节点暂无上报则按 vendor 返回 Mock 供演示。
    """
    result = await db.execute(select(ComputeNode).where(ComputeNode.id == node_id))
    n = result.scalar_one_or_none()
    if not n:
        raise HTTPException(404, "算力节点不存在")
    import socket
    hostname = socket.gethostname()
    is_local = not n.host or n.host.strip() == "" or n.host.strip() == hostname
    if is_local:
        info = await get_device_info(vendor=n.vendor or "nvidia", allow_mock=True)
    else:
        info = await get_device_info(vendor=n.vendor or "nvidia", allow_mock=True)
    return {
        "node_id": n.id,
        "available": info.get("available", False),
        "vendor": info.get("vendor", n.vendor),
        "mock": info.get("mock", False),
        "gpus": info.get("gpus", []),
    }


@router.post("")
async def create_compute_node(
    data: ComputeNodeCreate,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("compute_node:create")),
):
    r = await db.execute(select(ComputeNode).where(ComputeNode.name == data.name))
    if r.scalar_one_or_none():
        raise HTTPException(400, "节点名称已存在")
    n = ComputeNode(
        name=data.name,
        host=data.host or "",
        port=data.port or 0,
        vendor=data.vendor or "nvidia",
        device_count=data.device_count or 1,
        labels=json.dumps(data.labels if isinstance(data.labels, list) else []),
        status=data.status or "online",
        capacity=json.dumps(data.capacity or {}),
    )
    db.add(n)
    await db.commit()
    await db.refresh(n)
    return {"id": n.id, "name": n.name}


@router.patch("/{node_id}")
async def update_compute_node(
    node_id: int,
    data: ComputeNodeUpdate,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("compute_node:edit")),
):
    result = await db.execute(select(ComputeNode).where(ComputeNode.id == node_id))
    n = result.scalar_one_or_none()
    if not n:
        raise HTTPException(404, "算力节点不存在")
    if data.name is not None:
        n.name = data.name
    if data.host is not None:
        n.host = data.host
    if data.port is not None:
        n.port = data.port
    if data.vendor is not None:
        n.vendor = data.vendor
    if data.device_count is not None:
        n.device_count = data.device_count
    if data.labels is not None:
        n.labels = json.dumps(data.labels)
    if data.status is not None:
        n.status = data.status
    if data.capacity is not None:
        n.capacity = json.dumps(data.capacity)
    await db.commit()
    return {"message": "更新成功"}


@router.delete("/{node_id}")
async def delete_compute_node(
    node_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("compute_node:delete")),
):
    result = await db.execute(select(ComputeNode).where(ComputeNode.id == node_id))
    n = result.scalar_one_or_none()
    if not n:
        raise HTTPException(404, "算力节点不存在")
    await db.delete(n)
    await db.commit()
    return {"message": "删除成功"}
