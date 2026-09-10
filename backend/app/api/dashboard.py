from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from datetime import datetime, timedelta

from app.database import get_db
from app.models import Task, Dataset, User, FinetunedModel, ComputeNode, BaseModel
from app.api.deps import require_permission
from app.api.compute_nodes import _collect_node_usage, _summary_from_usage, _parse_int_list
from app.services.rbac import get_user_data_scope
from app.services.task_status import ACTIVE_TASK_STATUSES

router = APIRouter()


def _apply_own_created_by(q, column, current: User, scope: str):
    if scope == "own":
        return q.where(column == current.id)
    return q


def _apply_dataset_scope(q, current: User, scope: str):
    if scope == "own":
        return q.where(or_(Dataset.created_by == current.id, Dataset.created_by.is_(None)))
    return q


def _serialize_task(t: Task, node_names: dict[int, str]) -> dict:
    node_id = t.assigned_node_id
    return {
        "id": t.id,
        "name": t.name,
        "status": t.status,
        "progress": t.progress or 0,
        "gpu_count": t.gpu_count or 0,
        "assigned_node_id": node_id,
        "assigned_node_name": node_names.get(node_id, "") if node_id else "",
        "assigned_gpu_indexes": _parse_int_list(t.assigned_gpu_indexes),
        "error_message": t.error_message or "",
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


@router.get("/stats")
async def get_stats(db: AsyncSession = Depends(get_db), current: User = Depends(require_permission("dashboard:view"))):
    scope = await get_user_data_scope(db, current)
    task_q = _apply_own_created_by(select(func.count(Task.id)), Task.created_by, current, scope)
    model_q = _apply_own_created_by(select(func.count(FinetunedModel.id)), FinetunedModel.created_by, current, scope)
    dataset_q = _apply_dataset_scope(select(func.count(Dataset.id)), current, scope)
    total_users = await db.scalar(select(func.count(User.id)))
    total_tasks = await db.scalar(task_q)
    running_tasks = await db.scalar(task_q.where(Task.status.in_(ACTIVE_TASK_STATUSES)))
    running_strict = await db.scalar(task_q.where(Task.status == "running"))
    completed_tasks = await db.scalar(task_q.where(Task.status == "completed"))
    failed_tasks = await db.scalar(task_q.where(Task.status == "failed"))
    total_datasets = await db.scalar(dataset_q)
    total_models = await db.scalar(model_q)
    deployed_models = await db.scalar(model_q.where(FinetunedModel.deployed == 1))
    total_base_models = await db.scalar(select(func.count(BaseModel.id)))
    undeployed_models = (total_models or 0) - (deployed_models or 0)

    return {
        "total_users": total_users or 0,
        "total_tasks": total_tasks or 0,
        "running_tasks": running_tasks or 0,
        "running_strict": running_strict or 0,
        "completed_tasks": completed_tasks or 0,
        "failed_tasks": failed_tasks or 0,
        "total_datasets": total_datasets or 0,
        "total_models": total_models or 0,
        "deployed_models": deployed_models or 0,
        "undeployed_models": max(0, undeployed_models),
        "total_base_models": total_base_models or 0,
    }


@router.get("/workbench")
async def get_workbench(db: AsyncSession = Depends(get_db), current: User = Depends(require_permission("dashboard:view"))):
    """工作台：待办列表 + GPU 占用矩阵（训练/部署）"""
    scope = await get_user_data_scope(db, current)
    node_rows = (await db.execute(select(ComputeNode).order_by(ComputeNode.id))).scalars().all()
    node_names = {n.id: n.name for n in node_rows}

    running_stmt = _apply_own_created_by(
        select(Task).where(Task.status.in_(ACTIVE_TASK_STATUSES)), Task.created_by, current, scope
    ).order_by(Task.updated_at.desc()).limit(8)
    failed_stmt = _apply_own_created_by(
        select(Task).where(Task.status == "failed"), Task.created_by, current, scope
    ).order_by(Task.updated_at.desc()).limit(8)
    undeployed_stmt = _apply_own_created_by(
        select(FinetunedModel).where(FinetunedModel.deployed == 0), FinetunedModel.created_by, current, scope
    ).order_by(FinetunedModel.created_at.desc()).limit(8)
    running_q = await db.execute(running_stmt)
    failed_q = await db.execute(failed_stmt)
    undeployed_q = await db.execute(undeployed_stmt)

    usage_map = await _collect_node_usage(db, [n.id for n in node_rows])
    matrix = []
    gpu_used_total = 0
    gpu_total = 0
    for n in node_rows:
        usage = usage_map.get(n.id, {"tasks": [], "models": [], "gpu_assignments": {}})
        summary = _summary_from_usage(n.device_count or 0, usage)
        gpu_used_total += summary["gpu_used"]
        gpu_total += summary["gpu_total"]
        gpus = []
        for i in range(n.device_count or 0):
            raw = usage.get("gpu_assignments", {}).get(i) or usage.get("gpu_assignments", {}).get(str(i)) or []
            occupants = [
                {
                    "kind": item.get("type"),
                    "id": item.get("id"),
                    "name": item.get("name") or "",
                    "status": item.get("status"),
                    "eta_at": item.get("eta_at"),
                    "eta_label": item.get("eta_label") or "",
                    "size_gb": item.get("size_gb"),
                    "gpu_memory_utilization": item.get("gpu_memory_utilization"),
                }
                for item in raw
            ]
            hw = (usage.get("device_gpus") or {}).get(i) or (usage.get("device_gpus") or {}).get(str(i)) or {}
            gpus.append({
                "index": i,
                "busy": bool(occupants) or i in summary["gpu_used_indexes"],
                "occupants": occupants,
                "memory_used_mb": hw.get("memory_used_mb"),
                "memory_total_mb": hw.get("memory_total_mb"),
                "memory_percent": hw.get("memory_percent"),
            })
        matrix.append({
            "id": n.id,
            "name": n.name,
            "host": n.host or "",
            "status": n.status or "offline",
            "device_count": n.device_count or 0,
            "gpu_used": summary["gpu_used"],
            "gpus": gpus,
        })

    return {
        "running_tasks": [_serialize_task(t, node_names) for t in running_q.scalars().all()],
        "failed_tasks": [_serialize_task(t, node_names) for t in failed_q.scalars().all()],
        "pending_deploy_models": [
            {
                "id": m.id,
                "name": m.name,
                "version": m.version or "",
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in undeployed_q.scalars().all()
        ],
        "gpu_matrix": matrix,
        "gpu_used": gpu_used_total,
        "gpu_total": gpu_total,
    }


@router.get("/task-trend")
async def get_task_trend(db: AsyncSession = Depends(get_db), current: User = Depends(require_permission("dashboard:view"))):
    # 近7天任务趋势（真实数据 + 不足时 mock 补全）
    scope = await get_user_data_scope(db, current)
    trend_q = select(func.date(Task.created_at).label("date"), func.count(Task.id).label("count")).where(
        Task.created_at >= datetime.utcnow() - timedelta(days=7)
    )
    trend_q = _apply_own_created_by(trend_q, Task.created_by, current, scope)
    result = await db.execute(
        trend_q.group_by(func.date(Task.created_at)).order_by(func.date(Task.created_at))
    )
    rows = result.all()
    dates = []
    counts = []
    for i in range(7):
        d = (datetime.utcnow() - timedelta(days=6 - i)).date().isoformat()
        dates.append(d)
        c = next((r[1] for r in rows if str(r[0]) == d), 0)
        counts.append(int(c) if c else 0)
    return {"dates": dates, "counts": counts}

@router.get("/gpu-usage")
async def get_gpu_usage(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("dashboard:view")),
):
    """仪表盘 GPU 使用率：与系统监控一致，来自真实 nvidia-smi；附带该卡上的模型权重与推理预留。"""
    import socket
    from app.config import settings
    from app.api.system_monitor import _get_gpu_info
    gpu = await _get_gpu_info()
    if not gpu.get("available") or not gpu.get("gpus"):
        return {
            "available": False,
            "gpus": [],
            "mock": gpu.get("mock", False),
            "error": gpu.get("error"),
            "mock_reason": gpu.get("mock_reason"),
            "nvidia_smi": gpu.get("nvidia_smi"),
        }
    node_rows = (await db.execute(select(ComputeNode).order_by(ComputeNode.id))).scalars().all()
    hostname = socket.gethostname()
    local_hosts = {hostname, settings.TRAINING_NODE_HOST or "", ""}
    local = next((n for n in node_rows if (n.host or "") in local_hosts or (n.host or "") == hostname), None)
    if local is None and node_rows:
        local = node_rows[0]
    assignments = {}
    if local:
        usage_map = await _collect_node_usage(db, [local.id])
        assignments = (usage_map.get(local.id) or {}).get("gpu_assignments") or {}
    gpus = []
    for g in gpu["gpus"]:
        idx = g.get("index", 0)
        models = [a for a in (assignments.get(idx) or assignments.get(str(idx)) or []) if a.get("type") == "model"]
        sizes = [float(m["size_gb"]) for m in models if m.get("size_gb")]
        gmus = [float(m["gpu_memory_utilization"]) for m in models if m.get("gpu_memory_utilization") is not None]
        gpus.append({
            "index": idx,
            "name": g.get("name", ""),
            "utilization_percent": g.get("utilization_percent") or 0,
            "memory_used_mb": g.get("memory_used_mb"),
            "memory_total_mb": g.get("memory_total_mb"),
            "memory_free_mb": g.get("memory_free_mb"),
            "memory_percent": g.get("memory_percent"),
            "processes": g.get("processes") or [],
            "model_size_gb": round(sum(sizes), 2) if sizes else None,
            "gpu_memory_utilization": max(gmus) if gmus else None,
            "model_names": [m.get("name") or "" for m in models],
        })
    return {
        "available": True,
        "gpus": gpus,
        "mock": gpu.get("mock", False),
        "nvidia_smi": gpu.get("nvidia_smi"),
    }
