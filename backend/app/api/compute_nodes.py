"""算力节点 API - CRUD、节点当前设备状态、GPU 占用与绑定关系"""
import json
import socket
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, not_
from pydantic import BaseModel as PydanticBase

from app.database import get_db
from app.models import ComputeNode, User, Task, FinetunedModel
from app.api.deps import require_permission
from app.services.device_info import get_device_info, get_local_device_groups, is_local_compute_host
from app.services.real_model_env import discover_local_node
from app.services.gpu_eta import estimate_model_release, estimate_task_release
from app.services.gpu_occupancy import resolve_gpu_indexes
from app.config import settings
from app.services.task_status import ACTIVE_TASK_STATUSES

router = APIRouter()


def _parse_labels(s: str | None) -> list[str]:
    if not s:
        return []
    try:
        out = json.loads(s)
        return [str(x) for x in out] if isinstance(out, list) else []
    except Exception:
        return []


def _parse_int_list(s: str | None) -> list[int]:
    if not s:
        return []
    try:
        out = json.loads(s)
    except Exception:
        return []
    if not isinstance(out, list):
        return []
    res = []
    for v in out:
        try:
            res.append(int(v))
        except (TypeError, ValueError):
            continue
    return res


def _used_indexes(out: dict[int, dict], node_id: int) -> set[int]:
    return {int(i) for i in (out.get(node_id) or {}).get("gpu_assignments", {}).keys()}


def _attach_assignment(out: dict[int, dict], node_id: int, indexes: list[int], payload: dict) -> None:
    for idx in indexes:
        out[node_id]["gpu_assignments"].setdefault(idx, []).append(payload)


def _model_vram_meta(mconfig: str | None, size_gb: float | None) -> tuple[float | None, float | None]:
    """从部署配置取出 gpu_memory_utilization；模型权重大小用 size_gb。"""
    gmu = None
    try:
        cfg = json.loads(mconfig or "{}")
        if isinstance(cfg, dict) and cfg.get("gpu_memory_utilization") is not None:
            gmu = float(cfg.get("gpu_memory_utilization"))
    except (TypeError, ValueError, json.JSONDecodeError):
        gmu = None
    weight = None
    try:
        if size_gb is not None and float(size_gb) > 0:
            weight = round(float(size_gb), 2)
    except (TypeError, ValueError):
        weight = None
    return weight, gmu


async def _collect_node_usage(db: AsyncSession, node_ids: list[int]) -> dict[int, dict]:
    """
    一次性查询若干节点上的运行中任务与已部署模型，返回 {node_id: {tasks, models, gpu_assignments}}.
    gpu_assignments[index] = list of {type, id, name}.
    未勾选具体 GPU 但系统仍会占卡时，按卡数/gpu_idx 补齐占用，避免工作台显示空闲。
    """
    out: dict[int, dict] = {nid: {"tasks": [], "models": [], "gpu_assignments": {}} for nid in node_ids}
    if not node_ids:
        return out
    node_rows = (await db.execute(select(ComputeNode).where(ComputeNode.id.in_(node_ids)))).scalars().all()
    node_map = {n.id: n for n in node_rows}
    default_nodes = {}
    for node in sorted(node_rows, key=lambda node: (node.host != settings.TRAINING_NODE_HOST, node.id)):
        if is_local_compute_host(node.host):
            default_nodes.setdefault(node.vendor or "nvidia", node.id)

    tr = await db.execute(
        select(
            Task.id, Task.name, Task.status, Task.gpu_count, Task.assigned_node_id, Task.assigned_gpu_indexes,
            Task.progress, Task.training_started_at, Task.training_config,
        )
        .where(Task.assigned_node_id.in_(node_ids), Task.status.in_(ACTIVE_TASK_STATUSES))
        .order_by(Task.id)
    )
    pending_tasks = []
    for tid, tname, tstatus, tgpu, tnode, tindexes, tprogress, tstarted, tcfg in tr.all():
        eta = estimate_task_release(
            status=tstatus, progress=tprogress, started_at=tstarted, training_config=tcfg,
        )
        item = {
            "id": tid,
            "name": tname,
            "status": tstatus,
            "gpu_count": tgpu or 0,
            "gpu_indexes": _parse_int_list(tindexes),
            "progress": tprogress or 0,
            "eta_at": eta["eta_at"],
            "eta_label": eta["eta_label"],
            "_node": tnode,
        }
        if item["gpu_indexes"]:
            device_count = node_map.get(tnode).device_count if node_map.get(tnode) else 0
            item["gpu_indexes"] = resolve_gpu_indexes(
                item["gpu_indexes"], count=item["gpu_count"], device_count=device_count or 0, used=set()
            )
            item.pop("_node", None)
            out[tnode]["tasks"].append(item)
            _attach_assignment(out, tnode, item["gpu_indexes"], {
                "type": "task", "id": tid, "name": tname, "status": tstatus,
                "eta_at": eta["eta_at"], "eta_label": eta["eta_label"],
            })
        else:
            pending_tasks.append(item)
    for item in pending_tasks:
        tnode = item.pop("_node")
        device_count = node_map.get(tnode).device_count if node_map.get(tnode) else 0
        item["gpu_indexes"] = resolve_gpu_indexes(
            [], count=item["gpu_count"], device_count=device_count or 0, used=_used_indexes(out, tnode)
        )
        out[tnode]["tasks"].append(item)
        _attach_assignment(out, tnode, item["gpu_indexes"], {
            "type": "task", "id": item["id"], "name": item["name"], "status": item["status"],
            "eta_at": item["eta_at"], "eta_label": item["eta_label"],
        })

    mr = await db.execute(
        select(FinetunedModel.id, FinetunedModel.name, FinetunedModel.version,
               FinetunedModel.endpoint, FinetunedModel.deployed_node_id,
               FinetunedModel.deployed_gpu_indexes, FinetunedModel.deploy_config_json,
               FinetunedModel.size_gb, FinetunedModel.hardware_type)
        .where(FinetunedModel.deployed == 1)
        .order_by(FinetunedModel.id)
    )
    pending_models = []
    for mid, mname, mversion, mendpoint, mnode, mindexes, mconfig, msize, vendor in mr.all():
        node_id = mnode if mnode is not None else default_nodes.get(vendor or "nvidia")
        if node_id is None or node_id not in out:
            continue
        preferred = None
        try:
            cfg = json.loads(mconfig or "{}")
            if isinstance(cfg, dict) and cfg.get("gpu_idx") is not None:
                preferred = int(cfg.get("gpu_idx"))
        except (TypeError, ValueError, json.JSONDecodeError):
            preferred = None
        weight_gb, gmu = _model_vram_meta(mconfig, msize)
        meta_eta = estimate_model_release()
        item = {
            "id": mid,
            "name": mname,
            "version": mversion or "",
            "endpoint": mendpoint or "",
            "gpu_indexes": _parse_int_list(mindexes),
            "size_gb": weight_gb,
            "gpu_memory_utilization": gmu,
            "eta_at": meta_eta["eta_at"],
            "eta_label": meta_eta["eta_label"],
            "_node": node_id,
            "_preferred": preferred,
        }
        model_assignment = {
            "type": "model", "id": mid, "name": f"{mname} {mversion}".strip(),
            "size_gb": weight_gb, "gpu_memory_utilization": gmu,
            "eta_at": meta_eta["eta_at"], "eta_label": meta_eta["eta_label"],
        }
        if item["gpu_indexes"]:
            device_count = node_map.get(node_id).device_count if node_map.get(node_id) else 0
            item["gpu_indexes"] = resolve_gpu_indexes(
                item["gpu_indexes"], count=1, device_count=device_count or 0, used=set(), preferred=preferred
            )
            item.pop("_node", None)
            item.pop("_preferred", None)
            out[node_id]["models"].append(item)
            _attach_assignment(out, node_id, item["gpu_indexes"], model_assignment)
        else:
            pending_models.append(item)
    for item in pending_models:
        node_id = item.pop("_node")
        preferred = item.pop("_preferred", None)
        device_count = node_map.get(node_id).device_count if node_map.get(node_id) else 0
        item["gpu_indexes"] = resolve_gpu_indexes(
            [], count=1, device_count=device_count or 0, used=_used_indexes(out, node_id), preferred=preferred
        )
        out[node_id]["models"].append(item)
        _attach_assignment(out, node_id, item["gpu_indexes"], {
            "type": "model", "id": item["id"], "name": f"{item['name']} {item['version']}".strip(),
            "size_gb": item.get("size_gb"), "gpu_memory_utilization": item.get("gpu_memory_utilization"),
            "eta_at": item["eta_at"], "eta_label": item["eta_label"],
        })
    await _overlay_local_hardware_occupancy(out, node_map)
    return out


async def _overlay_local_hardware_occupancy(out: dict[int, dict], node_map: dict[int, ComputeNode]) -> None:
    """Overlay actual device occupancy on the matching local vendor node."""
    from app.services.gpu_occupancy import hardware_busy_assignments, hardware_gpu_stats, merge_hardware_assignments

    local_nodes = [node for node in node_map.values() if node.id in out and is_local_compute_host(node.host)]
    if not local_nodes:
        return
    groups = {info["vendor"]: info for info in await get_local_device_groups()}
    for node in local_nodes:
        info = groups.get(node.vendor or "nvidia", {})
        gpus = info.get("gpus", [])
        if node.vendor == "ascend" and not info.get("available"):
            gpus = [dict(index=index, vendor="ascend") for index in range(node.device_count or 0)]
        merge_hardware_assignments(out[node.id], hardware_busy_assignments(gpus, node.device_count or 0))
        out[node.id]["device_gpus"] = hardware_gpu_stats(gpus)


def _summary_from_usage(device_count: int, usage: dict) -> dict:
    used_indexes: set[int] = set()
    for t in usage.get("tasks", []):
        used_indexes.update(t.get("gpu_indexes") or [])
    for m in usage.get("models", []):
        used_indexes.update(m.get("gpu_indexes") or [])
    for raw_idx in usage.get("gpu_assignments", {}):
        try:
            used_indexes.add(int(raw_idx))
        except (TypeError, ValueError):
            continue
    used_indexes = {i for i in used_indexes if 0 <= i < device_count}
    return {
        "gpu_total": device_count,
        "gpu_used": len(used_indexes),
        "gpu_used_indexes": sorted(used_indexes),
        "task_count": len(usage.get("tasks", [])),
        "model_count": len(usage.get("models", [])),
    }


def _device_gpu(usage: dict, index: int) -> dict:
    raw = usage.get("device_gpus") or {}
    return raw.get(index) or raw.get(str(index)) or {}


def _gpu_slot(index: int, usage: dict, used_indexes: set[int]) -> dict:
    hw = _device_gpu(usage, index)
    assignments = (usage.get("gpu_assignments") or {}).get(index) or (usage.get("gpu_assignments") or {}).get(str(index)) or []
    return {
        "index": index,
        "in_use": index in used_indexes,
        "assignments": assignments,
        "memory_used_mb": hw.get("memory_used_mb"),
        "memory_total_mb": hw.get("memory_total_mb"),
        "memory_percent": hw.get("memory_percent"),
        "utilization_percent": hw.get("utilization_percent"),
    }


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
    usage_map = await _collect_node_usage(db, [n.id for n in items])
    payload = []
    for n in items:
        usage = usage_map.get(n.id, {"tasks": [], "models": [], "gpu_assignments": {}})
        summary = _summary_from_usage(n.device_count or 0, usage)
        payload.append({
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
            "gpu_total": summary["gpu_total"],
            "gpu_used": summary["gpu_used"],
            "gpu_used_indexes": summary["gpu_used_indexes"],
            "active_task_count": summary["task_count"],
            "deployed_model_count": summary["model_count"],
            "active_tasks": usage.get("tasks", []),
            "deployed_models": usage.get("models", []),
        })
    return {"items": payload, "total": total or 0}


@router.get("/options")
async def list_compute_node_options(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("compute_node:list")),
):
    """下拉选项：仅在线节点，含 GPU 占用情况方便前端按需选择具体 GPU"""
    local_host = socket.gethostname()
    local_hosts = ["", "localhost", "127.0.0.1", "::1", local_host, settings.TRAINING_NODE_HOST]
    result = await db.execute(
        select(ComputeNode)
        .where(
            ComputeNode.status == "online",
            ComputeNode.host.in_(local_hosts),
            not_(ComputeNode.name.ilike("%cloud%")),
            not_(ComputeNode.name.ilike("%云%")),
        )
        .order_by(ComputeNode.name)
    )
    nodes = result.scalars().all()
    groups = {info["vendor"]: info for info in await get_local_device_groups()} if nodes else {}
    for node in nodes:
        info = groups.get(node.vendor or "nvidia", {})
        if info.get("available") and node.device_count != len(info["gpus"]):
            node.device_count = len(info["gpus"])
    if db.dirty:
        await db.commit()
    usage_map = await _collect_node_usage(db, [n.id for n in nodes])
    out = []
    for n in nodes:
        usage = usage_map.get(n.id, {"tasks": [], "models": [], "gpu_assignments": {}})
        summary = _summary_from_usage(n.device_count or 0, usage)
        out.append({
            "id": n.id,
            "name": n.name,
            "host": n.host or "",
            "vendor": n.vendor,
            "device_count": n.device_count,
            "gpu_used": summary["gpu_used"],
            "gpu_used_indexes": summary["gpu_used_indexes"],
        })
    return out


@router.post("/sync-real")
async def sync_real_compute_nodes(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("compute_node:edit")),
):
    discovered_nodes = await discover_local_node()
    if not discovered_nodes:
        raise HTTPException(503, "未检测到本机 NVIDIA GPU 或昇腾 NPU")
    for discovered in discovered_nodes:
        nodes = (await db.scalars(select(ComputeNode).where(
            ComputeNode.vendor == discovered["vendor"],
        ).order_by(ComputeNode.id))).all()
        node = next((item for item in nodes if item.host == discovered["host"]), None)
        if node is None:
            node = next((item for item in nodes if is_local_compute_host(item.host)), None)
        if node is None:
            node = ComputeNode(host=discovered["host"], vendor=discovered["vendor"])
            db.add(node)
        node.name = discovered["name"]
        node.port = discovered["port"]
        node.device_count = discovered["device_count"]
        node.labels = json.dumps(discovered["labels"])
        node.status = discovered["status"]
        node.capacity = json.dumps(discovered["capacity"])
    await db.commit()
    return {
        "message": "节点同步完成",
        "device_count": sum(node["device_count"] for node in discovered_nodes),
        "labels": sorted({label for node in discovered_nodes for label in node["labels"]}),
    }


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
    usage_map = await _collect_node_usage(db, [n.id])
    usage = usage_map.get(n.id, {"tasks": [], "models": [], "gpu_assignments": {}})
    summary = _summary_from_usage(n.device_count or 0, usage)
    gpus = [_gpu_slot(i, usage, set(summary["gpu_used_indexes"])) for i in range(n.device_count or 0)]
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
        "gpu_total": summary["gpu_total"],
        "gpu_used": summary["gpu_used"],
        "gpu_used_indexes": summary["gpu_used_indexes"],
        "gpus": gpus,
        "active_task_count": summary["task_count"],
        "deployed_model_count": summary["model_count"],
        "active_tasks": usage["tasks"],
        "deployed_models": usage["models"],
    }


@router.get("/{node_id}/gpu-usage")
async def get_compute_node_gpu_usage(
    node_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("compute_node:view")),
):
    """
    返回该节点每张 GPU 的占用情况，可与 /stats 的实时设备数据并用：
    {
        "device_count": n,
        "gpus": [{"index": 0, "in_use": true, "assignments": [{"type":"task","id":1,"name":"..."}]}, ...],
        "active_tasks": [...],
        "deployed_models": [...]
    }
    """
    result = await db.execute(select(ComputeNode).where(ComputeNode.id == node_id))
    n = result.scalar_one_or_none()
    if not n:
        raise HTTPException(404, "算力节点不存在")
    usage_map = await _collect_node_usage(db, [n.id])
    usage = usage_map.get(n.id, {"tasks": [], "models": [], "gpu_assignments": {}})
    summary = _summary_from_usage(n.device_count or 0, usage)
    gpus = [_gpu_slot(i, usage, set(summary["gpu_used_indexes"])) for i in range(n.device_count or 0)]
    return {
        "node_id": n.id,
        "device_count": n.device_count or 0,
        "gpu_used": summary["gpu_used"],
        "gpu_used_indexes": summary["gpu_used_indexes"],
        "gpus": gpus,
        "active_tasks": usage["tasks"],
        "deployed_models": usage["models"],
    }


@router.get("/{node_id}/stats")
async def get_compute_node_stats(
    node_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("compute_node:view")),
):
    """
    节点当前设备状态。这里默认只返回真实硬件数据。
    """
    result = await db.execute(select(ComputeNode).where(ComputeNode.id == node_id))
    n = result.scalar_one_or_none()
    if not n:
        raise HTTPException(404, "算力节点不存在")
    if is_local_compute_host(n.host):
        info = await get_device_info(
            vendor=n.vendor or "nvidia", allow_mock=False, nvidia_smi_path=settings.NVIDIA_SMI_PATH or None,
        )
    else:
        info = {"available": False, "error": "远程节点未接入实时采集"}
    usage_map = await _collect_node_usage(db, [n.id])
    assignments = (usage_map.get(n.id) or {}).get("gpu_assignments") or {}
    gpus = []
    for g in info.get("gpus", []) or []:
        idx = g.get("index", 0)
        models = [a for a in (assignments.get(idx) or assignments.get(str(idx)) or []) if a.get("type") == "model"]
        sizes = [float(m["size_gb"]) for m in models if m.get("size_gb")]
        gmus = [float(m["gpu_memory_utilization"]) for m in models if m.get("gpu_memory_utilization") is not None]
        item = dict(g)
        item["model_size_gb"] = round(sum(sizes), 2) if sizes else None
        item["gpu_memory_utilization"] = max(gmus) if gmus else None
        gpus.append(item)
    return {
        "node_id": n.id,
        "available": info.get("available", False),
        "vendor": info.get("vendor", n.vendor),
        "error": info.get("error"),
        "nvidia_smi": info.get("nvidia_smi"),
        "gpus": gpus,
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
