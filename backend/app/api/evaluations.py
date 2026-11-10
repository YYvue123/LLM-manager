"""模型评估 API：创建、列表、详情、停止；支持从模型或任务 checkpoint 发起"""
import json
import os
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, or_, asc, desc
from pydantic import BaseModel, Field

from app.database import get_db, async_session
from app.models import ModelEvaluation, FinetunedModel, Task, Dataset, User, Notification
from app.api.deps import require_permission
from app.services.rbac import get_user_data_scope, dataset_visible_under_data_scope
from app.services.audit import log_audit, get_client_ip
from app.config import settings
from app.services.evaluation_runner import EvaluationRunner
from app.services.eval_inference import inference_target_ready, resolve_platform_inference_target

router = APIRouter()


def _serialize_dt(dt):
    """SQLite 可能返回 datetime 或 str，统一转为 ISO 字符串"""
    if dt is None:
        return None
    if hasattr(dt, "isoformat"):
        return dt.isoformat()
    return str(dt)


def _safe_float(val, default: float = 0.0):
    """保证返回 float，避免 SQLite 返回 str 导致前端报错"""
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_json_loads(val, default=None):
    if default is None:
        default = {}
    if val is None or val == "":
        return default
    if isinstance(val, dict):
        return val
    try:
        return json.loads(val) if isinstance(val, str) else default
    except Exception:
        return default


def _resolve_model_path(target_type: str, model_id: int | None, task_id: int | None, checkpoint_step: int | None, db_model=None) -> str | None:
    """解析评估目标对应的目录路径（用于后续真实模型加载；当前模拟可不依赖存在）"""
    if target_type == "model" and model_id and db_model:
        if db_model.path:
            p = db_model.path
            return os.path.abspath(p) if os.path.isabs(p) else os.path.abspath(os.path.join(settings.MODELS_DIR, os.path.basename(p)))
        if db_model.task_id:
            return os.path.abspath(os.path.join(settings.MODELS_DIR, f"task_{db_model.task_id}"))
        return None
    if target_type == "checkpoint" and task_id is not None and checkpoint_step is not None:
        return os.path.abspath(os.path.join(settings.MODELS_DIR, f"task_{task_id}", f"checkpoint-{checkpoint_step}"))
    return None


class EvaluationCreateBody(BaseModel):
    target_type: str = Field(..., description="model | checkpoint")
    model_id: int | None = Field(None, description="target_type=model 时必填")
    task_id: int | None = Field(None, description="target_type=checkpoint 时必填")
    checkpoint_step: int | None = Field(None, description="target_type=checkpoint 时必填")
    dataset_id: int = Field(..., description="评估集 ID")
    name: str | None = Field(None, description="可选，不填则自动生成")
    eval_config: dict = Field(default_factory=dict, description="评估参数")



async def _evaluation_cancelled(evaluation_id: int) -> bool:
    async with async_session() as db:
        r = await db.execute(select(ModelEvaluation.status).where(ModelEvaluation.id == evaluation_id))
        return r.scalar_one_or_none() in ("cancelled", "failed")


async def _update_eval_callback(evaluation_id: int, data: dict):
    async with async_session() as db:
        await db.execute(update(ModelEvaluation).where(ModelEvaluation.id == evaluation_id).values(**data))
        await db.commit()
        # 评估结束（成功/失败/取消）时给创建者发通知
        if data.get("status") in ("completed", "failed", "cancelled"):
            r = await db.execute(select(ModelEvaluation).where(ModelEvaluation.id == evaluation_id))
            e = r.scalar_one_or_none()
            if e and getattr(e, "created_by", None):
                n_type = "success" if data.get("status") == "completed" else ("error" if data.get("status") == "failed" else "warning")
                title = "评估完成" if data.get("status") == "completed" else ("评估失败" if data.get("status") == "failed" else "评估已取消")
                msg = getattr(e, "name", "") or f"评估 #{evaluation_id}"
                if data.get("status") == "failed" and data.get("error_message"):
                    msg = f"{msg}\n原因: {data.get('error_message')}"
                db.add(Notification(
                    user_id=e.created_by,
                    title=title,
                    message=msg[:1000],
                    type=n_type,
                ))
                await db.commit()


@router.post("")
async def create_evaluation(
    body: EvaluationCreateBody,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:evaluate")),
):
    """创建并启动一次评估任务"""
    if body.target_type not in ("model", "checkpoint"):
        raise HTTPException(400, "target_type 必须为 model 或 checkpoint")
    if body.target_type == "model":
        if body.model_id is None:
            raise HTTPException(400, "target_type=model 时需提供 model_id")
        r = await db.execute(select(FinetunedModel).where(FinetunedModel.id == body.model_id))
        m = r.scalar_one_or_none()
        if not m:
            raise HTTPException(404, "微调模型不存在")
        scope = await get_user_data_scope(db, current)
        if scope == "own" and getattr(m, "created_by", None) != current.id:
            raise HTTPException(404, "微调模型不存在")
        model_path = _resolve_model_path("model", body.model_id, None, None, m)
        task_id, checkpoint_step = None, None
        target_label = m.name
    else:
        if body.task_id is None or body.checkpoint_step is None:
            raise HTTPException(400, "target_type=checkpoint 时需提供 task_id 与 checkpoint_step")
        r = await db.execute(select(Task).where(Task.id == body.task_id))
        t = r.scalar_one_or_none()
        if not t:
            raise HTTPException(404, "任务不存在")
        scope = await get_user_data_scope(db, current)
        if scope == "own" and getattr(t, "created_by", None) != current.id:
            raise HTTPException(404, "任务不存在")
        try:
            steps = json.loads(getattr(t, "checkpoint_steps", None) or "[]")
        except Exception:
            steps = []
        if body.checkpoint_step not in steps:
            raise HTTPException(400, f"该任务无 checkpoint-{body.checkpoint_step}，可用步数: {steps}")
        model_path = _resolve_model_path("checkpoint", None, body.task_id, body.checkpoint_step, None)
        m = None
        target_label = f"任务#{body.task_id} checkpoint-{body.checkpoint_step}"

    ds_r = await db.execute(select(Dataset).where(Dataset.id == body.dataset_id))
    ds = ds_r.scalar_one_or_none()
    if not ds:
        raise HTTPException(404, "数据集不存在")
    scope = await get_user_data_scope(db, current)
    if not dataset_visible_under_data_scope(getattr(ds, "created_by", None), current.id, scope):
        raise HTTPException(404, "数据集不存在")

    dataset_path = ds.file_path if (ds and os.path.isfile(getattr(ds, "file_path", ""))) else None
    name = body.name or f"{target_label} @ {ds.name} {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}"

    if body.target_type == "checkpoint":
        raise HTTPException(
            400,
            "真实推理评估暂不支持直接加载 Checkpoint 权重。请先部署该任务产出的微调模型，再以「微调模型」为目标发起评估。",
        )
    inference_target = await resolve_platform_inference_target(db, body.model_id)
    if not inference_target_ready(inference_target):
        raise HTTPException(400, "模型未部署或缺少 serving 名称，无法进行真实评估。请先在微调模型页部署该模型。")

    ev = ModelEvaluation(
        created_by=current.id,
        name=name,
        target_type=body.target_type,
        model_id=body.model_id,
        task_id=body.task_id,
        checkpoint_step=body.checkpoint_step,
        dataset_id=body.dataset_id,
        status="pending",
        progress=0.0,
        eval_config=json.dumps(body.eval_config or {}),
    )
    db.add(ev)
    await db.commit()
    await db.refresh(ev)
    evaluation_id = ev.id

    EvaluationRunner.start(
        evaluation_id,
        _update_eval_callback,
        eval_config=body.eval_config or {},
        dataset_path=dataset_path,
        model_path=model_path,
        target_type=body.target_type,
        inference_target=inference_target,
        should_cancel=lambda: _evaluation_cancelled(evaluation_id),
    )
    await log_audit(db, "model_evaluation", "create", user_id=current.id, username=getattr(current, "username", ""), target_id=evaluation_id, detail=name, ip=get_client_ip(request))
    await db.commit()
    return {"id": evaluation_id, "name": name, "status": "pending"}


@router.get("")
async def list_evaluations(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=500),
    status: str = Query("", description="pending | running | completed | failed | cancelled"),
    model_id: int = Query(None, description="按微调模型筛选"),
    task_id: int = Query(None, description="按任务筛选"),
    created_by: int = Query(None),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc"),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:evaluate")),
):
    q = select(ModelEvaluation)
    scope = await get_user_data_scope(db, current)
    if scope == "own":
        q = q.where(ModelEvaluation.created_by == current.id)
    if status:
        q = q.where(ModelEvaluation.status == status)
    if model_id is not None:
        q = q.where(ModelEvaluation.model_id == model_id)
    if task_id is not None:
        q = q.where(ModelEvaluation.task_id == task_id)
    if created_by is not None:
        q = q.where(ModelEvaluation.created_by == created_by)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    col_map = {
        "created_at": ModelEvaluation.created_at,
        "name": ModelEvaluation.name,
        "status": ModelEvaluation.status,
    }
    col = col_map.get(sort_by, ModelEvaluation.created_at)
    q = q.order_by(desc(col) if sort_order.lower() == "desc" else asc(col))
    q = q.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(q)
    items = result.scalars().all()
    report_preview = {}
    for e in items:
        try:
            r = json.loads(e.report or "{}")
            report_preview[e.id] = r
        except Exception:
            report_preview[e.id] = {}
    dataset_ids = {e.dataset_id for e in items}
    ds_map = {}
    if dataset_ids:
        ds_r = await db.execute(select(Dataset.id, Dataset.name).where(Dataset.id.in_(dataset_ids)))
        ds_map = {r[0]: r[1] for r in ds_r.all()}
    return {
        "items": [
            {
                "id": e.id,
                "name": e.name,
                "target_type": e.target_type,
                "model_id": e.model_id,
                "task_id": e.task_id,
                "checkpoint_step": e.checkpoint_step,
                "dataset_id": e.dataset_id,
                "dataset_name": ds_map.get(e.dataset_id, "-"),
                "status": e.status,
                "progress": _safe_float(e.progress),
                "report": report_preview.get(e.id),
                "error_message": e.error_message or "",
                "started_at": _serialize_dt(e.started_at),
                "finished_at": _serialize_dt(e.finished_at),
                "created_at": _serialize_dt(e.created_at),
                "created_by": e.created_by,
            }
            for e in items
        ],
        "total": total or 0,
    }


@router.get("/{evaluation_id}")
async def get_evaluation(
    evaluation_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:evaluate")),
):
    r = await db.execute(select(ModelEvaluation).where(ModelEvaluation.id == evaluation_id))
    e = r.scalar_one_or_none()
    if not e:
        raise HTTPException(404, "评估任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(e, "created_by", None) != current.id:
        raise HTTPException(404, "评估任务不存在")
    report = {}
    try:
        report = json.loads(e.report or "{}")
    except Exception:
        pass
    sample_results = None
    try:
        if e.sample_results:
            sample_results = json.loads(e.sample_results)
    except Exception:
        pass
    ds_name = "-"
    if e.dataset_id:
        ds_r = await db.execute(select(Dataset.name).where(Dataset.id == e.dataset_id))
        d = ds_r.scalar_one_or_none()
        if d is not None:
            ds_name = (d if isinstance(d, str) else str(d)) or "-"
    return {
        "id": e.id,
        "name": e.name,
        "target_type": e.target_type,
        "model_id": e.model_id,
        "task_id": e.task_id,
        "checkpoint_step": e.checkpoint_step,
        "dataset_id": e.dataset_id,
        "dataset_name": ds_name,
        "status": e.status,
        "progress": _safe_float(e.progress),
        "eval_config": _safe_json_loads(e.eval_config),
        "report": report,
        "sample_results": sample_results,
        "error_message": e.error_message or "",
        "started_at": _serialize_dt(e.started_at),
        "finished_at": _serialize_dt(e.finished_at),
        "created_at": _serialize_dt(e.created_at),
        "created_by": e.created_by,
    }


@router.post("/{evaluation_id}/stop")
async def stop_evaluation(
    evaluation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:evaluate")),
):
    r = await db.execute(select(ModelEvaluation).where(ModelEvaluation.id == evaluation_id))
    e = r.scalar_one_or_none()
    if not e:
        raise HTTPException(404, "评估任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(e, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    if e.status != "running":
        raise HTTPException(400, "只能停止运行中的评估")
    from app.services.evaluation_runner import pid_alive, terminal_update_from_saved
    local = EvaluationRunner.stop(evaluation_id)
    runner_pid = getattr(e, "runner_pid", None)
    sample_results = e.sample_results
    eval_config = e.eval_config
    await db.execute(
        update(ModelEvaluation)
        .where(ModelEvaluation.id == evaluation_id, ModelEvaluation.status == "running")
        .values(status="cancelled", error_message="用户终止", finished_at=datetime.utcnow())
    )
    await db.commit()
    if not local and not pid_alive(runner_pid):
        await _update_eval_callback(
            evaluation_id,
            terminal_update_from_saved(sample_results, eval_config, reason="用户终止"),
        )
    await log_audit(db, "model_evaluation", "stop", user_id=current.id, username=getattr(current, "username", ""), target_id=evaluation_id, detail=e.name, ip=get_client_ip(request))
    await db.commit()
    return {"message": "评估已终止", "status": "cancelled"}
