import json
import re
import os
import zipfile
import io
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, or_, asc, desc
from pydantic import BaseModel, field_validator

from app.database import get_db, async_session
from app.models import Task, FinetunedModel, BaseModel as BaseModelRecord, Dataset, Notification, Experiment, ComputeNode
from app.api.deps import get_current_user, require_permission
from app.services.rbac import get_user_data_scope
from app.services.task_status import parse_task_status_filter
from app.models import User
from app.services.training_simulator import TrainingSimulator
from app.services import tinyllava_runner as real_training
from app.services import training_artifacts
from app.services.compute_scheduler import find_node_for_task, assign_task_to_node
from app.training_params import validate_training_config, DEFAULT_TRAINING_CONFIG, TRAINING_PRESETS
from app.training_script import generate_training_script
from app.config import settings
from app.services.audit import log_audit, get_client_ip
from app.utils.download_ticket import create_download_ticket, verify_download_ticket

router = APIRouter()

# 训练参数规格（供前端表单渲染），group: basic|lr|optimizer|lora|advanced, advanced=True 放入折叠区
TRAINING_PARAMS_SPEC = [
    # 基础
    {"key": "per_device_train_batch_size", "label": "Batch Size", "control": "select", "default": 4, "group": "basic", "advanced": False,
     "options": [{"value": 1, "label": "1"}, {"value": 2, "label": "2"}, {"value": 4, "label": "4"}, {"value": 8, "label": "8"}, {"value": 16, "label": "16"}, {"value": 32, "label": "32"}]},
    {"key": "gradient_accumulation_steps", "label": "梯度累积步数", "control": "slider", "default": 4, "min": 1, "max": 32, "step": 1, "group": "basic", "advanced": False},
    {"key": "num_train_epochs", "label": "训练轮数", "control": "input-number", "default": 3, "min": 1, "max": 100, "group": "basic", "advanced": False},
    {"key": "max_seq_length", "label": "最大序列长度", "control": "select", "default": 512, "group": "basic", "advanced": False,
     "options": [{"value": 128, "label": "128"}, {"value": 256, "label": "256"}, {"value": 512, "label": "512"}, {"value": 1024, "label": "1024"}, {"value": 2048, "label": "2048"}, {"value": 4096, "label": "4096"}, {"value": 8192, "label": "8192"}]},
    {"key": "train_split_ratio", "label": "训练/验证集划分", "control": "select", "default": 1.0, "group": "basic", "advanced": False,
     "options": [{"value": 1.0, "label": "不划分"}, {"value": 0.95, "label": "95% 训练 / 5% 验证"}, {"value": 0.9, "label": "90% 训练 / 10% 验证"}, {"value": 0.85, "label": "85% 训练 / 15% 验证"}, {"value": 0.8, "label": "80% 训练 / 20% 验证"}]},
    # 学习率
    {"key": "learning_rate", "label": "学习率", "control": "select", "default": 2e-5, "group": "lr", "advanced": False,
     "options": [
         {"value": 5e-6, "label": "5e-6"},
         {"value": 1e-5, "label": "1e-5"},
         {"value": 2e-5, "label": "2e-5 (推荐)"},
         {"value": 3e-5, "label": "3e-5"},
         {"value": 5e-5, "label": "5e-5"},
         {"value": 1e-4, "label": "1e-4"},
         {"value": 2e-4, "label": "2e-4"},
     ]},
    {"key": "warmup_ratio", "label": "预热比例", "control": "slider", "default": 0.03, "min": 0, "max": 0.2, "step": 0.01, "group": "lr", "advanced": False},
    {"key": "lr_scheduler_type", "label": "学习率调度", "control": "select", "default": "cosine", "group": "lr", "advanced": False,
     "options": [{"value": "cosine", "label": "cosine"}, {"value": "linear", "label": "linear"}, {"value": "constant", "label": "constant"}]},
    # LoRA / QLoRA
    {"key": "use_lora", "label": "启用 LoRA", "control": "switch", "default": True, "group": "lora", "advanced": False},
    {"key": "quantization_bits", "label": "量化位数 (QLoRA)", "control": "select", "default": 0, "group": "lora", "advanced": False,
     "options": [{"value": 0, "label": "无"}, {"value": 4, "label": "4bit (QLoRA)"}, {"value": 8, "label": "8bit"}]},
    {"key": "lora_r", "label": "LoRA Rank", "control": "select", "default": 8, "group": "lora", "advanced": False,
     "options": [{"value": 4, "label": "4"}, {"value": 8, "label": "8"}, {"value": 16, "label": "16"}, {"value": 32, "label": "32"}, {"value": 64, "label": "64"}, {"value": 128, "label": "128"}]},
    {"key": "lora_alpha", "label": "LoRA Alpha", "control": "select", "default": 16, "group": "lora", "advanced": False,
     "options": [{"value": 8, "label": "8"}, {"value": 16, "label": "16"}, {"value": 32, "label": "32"}, {"value": 64, "label": "64"}, {"value": 128, "label": "128"}]},
    {"key": "lora_dropout", "label": "LoRA Dropout", "control": "slider", "default": 0.05, "min": 0, "max": 0.2, "step": 0.01, "group": "lora", "advanced": False},
    # 评估与保存
    {"key": "eval_strategy", "label": "评估策略", "control": "select", "default": "steps", "group": "eval_save", "advanced": False,
     "options": [{"value": "no", "label": "不评估"}, {"value": "steps", "label": "按步数 (eval_steps)"}, {"value": "epoch", "label": "按 epoch"}]},
    {"key": "eval_steps", "label": "评估间隔步数", "control": "input-number", "default": 100, "min": 1, "max": 10000, "group": "eval_save", "advanced": False},
    {"key": "save_steps", "label": "保存间隔步数", "control": "input-number", "default": 500, "min": 1, "max": 10000, "group": "eval_save", "advanced": False},
    {"key": "save_total_limit", "label": "最多保留 checkpoint 数", "control": "input-number", "default": 3, "min": 0, "max": 100, "group": "eval_save", "advanced": False},
    {"key": "gradient_checkpointing", "label": "梯度检查点", "control": "switch", "default": False, "group": "eval_save", "advanced": False},
    {"key": "early_stopping_patience", "label": "早停 patience", "control": "input-number", "default": 0, "min": 0, "max": 20, "group": "eval_save", "advanced": False},
    {"key": "early_stopping_metric", "label": "早停监控指标", "control": "select", "default": "eval_loss", "group": "eval_save", "advanced": False,
     "options": [{"value": "eval_loss", "label": "eval_loss"}, {"value": "train_loss", "label": "train_loss"}, {"value": "loss", "label": "loss"}]},
    # 高级（折叠）
    {"key": "weight_decay", "label": "权重衰减", "control": "slider", "default": 0.01, "min": 0, "max": 0.1, "step": 0.01, "group": "advanced", "advanced": True},
    {"key": "seed", "label": "随机种子", "control": "input-number", "default": 42, "min": 0, "max": 99999, "group": "advanced", "advanced": True},
    {"key": "bf16", "label": "BF16 混合精度", "control": "switch", "default": True, "group": "advanced", "advanced": True},
    {"key": "fp16", "label": "FP16 混合精度", "control": "switch", "default": False, "group": "advanced", "advanced": True},
]

GROUP_LABELS = {"basic": "基础参数", "lr": "学习率", "lora": "LoRA / QLoRA", "eval_save": "评估与保存", "advanced": "高级参数"}


@router.get("/training-params-spec")
async def get_training_params_spec(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("task:create")),
):
    """获取训练参数规格：分组、高级折叠、预设"""
    if settings.TRAINING_BACKEND == 'tinyllava':
        bases = (await db.scalars(select(BaseModelRecord))).all()
        supported_ids = [b.id for b in bases if real_training.supported_source(b.source_path)]
        from app.models import FinetunedModel
        fine_models=(await db.scalars(select(FinetunedModel))).all()
        fine_ids=[m.id for m in fine_models if real_training.supported_source(m.path)]
        from app.services.tinyllava_parameters import items, GROUPS, DEFAULTS
        return {'items': items(), 'groups': GROUPS, 'defaults': DEFAULTS,
                'backend': 'tinyllava', 'supported_base_model_ids': supported_ids, 'supported_finetuned_model_ids':fine_ids,
                'presets': [{'id': 'lora_default', 'label': 'Factory LoRA',
                'desc': 'Factory 原生参数；可使用图文 ZIP 或纯文本监督对话数据。',
                'config': DEFAULTS}]}
    presets = [
        {"id": k, "label": v["label"], "desc": v["desc"], "config": v["config"]}
        for k, v in TRAINING_PRESETS.items()
    ]
    return {
        "items": TRAINING_PARAMS_SPEC,
        "groups": GROUP_LABELS,
        "presets": presets,
        "defaults": DEFAULT_TRAINING_CONFIG,
    }


def _estimate_vram_and_time(
    model_size_gb: float,
    sample_count: int,
    batch_size: int,
    grad_accum: int,
    epochs: int,
    max_seq_length: int,
    use_lora: bool,
    quantization_bits: int,
    gpu_count: int,
    gradient_checkpointing: bool = False,
) -> dict:
    """粗略预估显存(GB)和训练时间(分钟)"""
    # 显存预估（单卡，经验公式）
    if not use_lora:
        vram_gb = model_size_gb * 5.5 + batch_size * max_seq_length * 0.004  # 全量微调
    elif quantization_bits == 4:
        vram_gb = model_size_gb * 0.6 + batch_size * max_seq_length * 0.003 + 2  # QLoRA 4bit
    elif quantization_bits == 8:
        vram_gb = model_size_gb * 1.2 + batch_size * max_seq_length * 0.003 + 1.5  # QLoRA 8bit
    else:
        vram_gb = model_size_gb * 2.2 + batch_size * max_seq_length * 0.003 + 1  # LoRA

    # 梯度检查点可显著降低显存（约 20–35%），以训练时间增加为代价
    if gradient_checkpointing:
        vram_gb = vram_gb * 0.72

    effective_batch = batch_size * grad_accum * gpu_count
    steps = max(1, int((sample_count / effective_batch) * epochs)) if sample_count > 0 else 100 * epochs
    # 每步约 2-4 秒（7B 级别），梯度检查点时约增加 20%
    sec_per_step = 2.5 * (model_size_gb / 7.0) ** 0.6
    if gradient_checkpointing:
        sec_per_step *= 1.2
    time_minutes = round(steps * sec_per_step / 60, 1)

    return {
        "vram_gb": round(vram_gb, 1),
        "vram_per_gpu_gb": round(vram_gb / gpu_count, 1),
        "estimated_steps": steps,
        "estimated_time_minutes": time_minutes,
    }


@router.get("/estimate")
async def estimate_training(
    model_size_gb: float = Query(7.0, ge=0.1, le=500, description="模型大小(GB)"),
    sample_count: int = Query(1000, ge=1, le=10000000),
    batch_size: int = Query(4, ge=1, le=64),
    grad_accum: int = Query(4, ge=1, le=128),
    epochs: int = Query(3, ge=1, le=100),
    max_seq_length: int = Query(512, ge=128, le=8192),
    use_lora: bool = Query(True),
    quantization_bits: int = Query(0, ge=0, le=8),
    gpu_count: int = Query(1, ge=1, le=8),
    gradient_checkpointing: bool = Query(False, description="梯度检查点，开启可降低显存"),
    _: User = Depends(require_permission("task:create")),
):
    """显存与训练时间预估"""
    return _estimate_vram_and_time(
        model_size_gb=model_size_gb,
        sample_count=sample_count,
        batch_size=batch_size,
        grad_accum=grad_accum,
        epochs=epochs,
        max_seq_length=max_seq_length,
        use_lora=use_lora,
        quantization_bits=quantization_bits,
        gpu_count=gpu_count,
        gradient_checkpointing=gradient_checkpointing,
    )


class TaskCreate(BaseModel):
    name: str
    source_type: str  # "base" | "finetuned"
    source_id: int  # base_model_id 或 parent_model_id
    dataset_id: int
    val_dataset_id: int | None = None  # 可选，按文件指定验证集
    gpu_count: int = 1
    training_config: dict | None = None  # 训练超参数，可选
    experiment_id: int | None = None  # 所属实验分组
    assigned_node_id: int | None = None  # 可选，指定算力节点；不填则调度器自动分配
    assigned_gpu_indexes: list[int] | None = None  # 可选，节点内的具体 GPU index 列表

    @field_validator("source_id", "dataset_id", "gpu_count", mode="before")
    @classmethod
    def coerce_int(cls, v):
        if isinstance(v, str) and v.isdigit():
            return int(v)
        return v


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


def _next_version(parent_version: str) -> str:
    """父版本 +0.1，如 v1.2 -> v1.3"""
    m = re.match(r"v?(\d+)\.(\d+)", parent_version or "v1.0")
    if m:
        major, minor = int(m.group(1)), int(m.group(2))
        return f"v{major}.{minor + 1}"
    return "v1.1"


async def _update_task_callback(task_id: int, data: dict):
    async with async_session() as db:
        # 训练开始：记录开始时间
        if data.get("status") == "running":
            data = {**data, "training_started_at": datetime.utcnow()}
        # 训练结束：计算时长
        if data.get("status") in ("completed", "failed"):
            r = await db.execute(select(Task).where(Task.id == task_id))
            t = r.scalar_one_or_none()
            started = getattr(t, "training_started_at", None) if t else None
            if started:
                duration = (datetime.utcnow() - started).total_seconds()
                data = {**data, "training_duration_seconds": duration}

        await db.execute(update(Task).where(Task.id == task_id).values(**data))
        # 训练完成/失败时推送通知给任务创建者
        if data.get("status") in ("completed", "failed"):
            result = await db.execute(select(Task).where(Task.id == task_id))
            t = result.scalar_one_or_none()
            if t and getattr(t, "created_by", None):
                n_type = "success" if data.get("status") == "completed" else "error"
                title = "训练任务完成" if data.get("status") == "completed" else "训练任务失败"
                msg = t.name
                if data.get("status") == "failed" and data.get("error_message"):
                    msg = f"{t.name}\n原因: {data.get('error_message')}"
                db.add(Notification(
                    user_id=t.created_by,
                    title=title,
                    message=msg,
                    type=n_type,
                ))
        if data.get("status") == "completed":
            result = await db.execute(select(Task).where(Task.id == task_id))
            t = result.scalar_one()
            # 计算版本和 lineage
            version = "v1.0"
            root_base_name = ""
            lineage = ""
            if t.base_model_id:
                # 来自基础模型 -> v1.0
                br = await db.execute(select(BaseModelRecord).where(BaseModelRecord.id == t.base_model_id))
                base = br.scalar_one_or_none()
                root_base_name = base.name if base else t.source_name
                lineage = f"{root_base_name} -> {t.name}-{version}"
            else:
                # 来自微调模型 -> version +0.1
                mr = await db.execute(select(FinetunedModel).where(FinetunedModel.id == t.parent_model_id))
                parent = mr.scalar_one_or_none()
                if parent:
                    version = _next_version(parent.version)
                    root_base_name = parent.root_base_name
                    lineage = f"{parent.lineage} -> {t.name}-{version}"
                else:
                    version = "v1.1"
                    root_base_name = t.source_name or ""
                    lineage = f"{t.source_name} -> {t.name}-{version}"
            training_config = getattr(t, "training_config", None) or "{}"
            mlflow_metrics = data.get("mlflow_metrics") or getattr(t, "mlflow_metrics", None) or "{}"
            model_path = f"{settings.MODELS_DIR}/task_{task_id}"
            model = FinetunedModel(
                name=f"{t.name}-ft",
                parent_base_id=t.base_model_id,
                parent_model_id=t.parent_model_id,
                root_base_name=root_base_name,
                version=version,
                size_gb=7.0,
                path=model_path,
                lineage=lineage,
                task_id=task_id,
                training_config=training_config,
                mlflow_metrics=mlflow_metrics,
                created_by=getattr(t, "created_by", None),
            )
            db.add(model)
            await db.flush()
            await db.execute(update(Task).where(Task.id == task_id).values(created_model_id=model.id))
        await db.commit()


def _parse_task_sort(sort_by: str, sort_order: str):
    col_map = {"created_at": Task.created_at, "name": Task.name, "status": Task.status, "gpu_count": Task.gpu_count, "progress": Task.progress, "id": Task.id}
    col = col_map.get(sort_by, Task.created_at)
    return desc(col) if sort_order.lower() == "desc" else asc(col)


@router.get("")
async def list_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=500),
    status: str = Query(""),
    search: str = Query("", description="搜索任务名称或训练源"),
    gpu_count: int = Query(None, description="按 GPU 数量筛选"),
    created_by: int = Query(None, description="创建人 user_id"),
    created_at_start: str = Query("", description="创建时间起 YYYY-MM-DD"),
    created_at_end: str = Query("", description="创建时间止 YYYY-MM-DD"),
    experiment_id: int = Query(None, description="按实验分组筛选"),
    dataset_id: int = Query(None, description="按数据集筛选（用于实验对比）"),
    sort_by: str = Query("created_at", description="created_at, name, status, gpu_count, progress, id"),
    sort_order: str = Query("desc", description="asc, desc"),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:list")),
):
    q = select(Task)
    scope = await get_user_data_scope(db, current)
    if scope == "own":
        q = q.where(Task.created_by == current.id)
    statuses = parse_task_status_filter(status)
    if len(statuses) == 1:
        q = q.where(Task.status == statuses[0])
    elif statuses:
        q = q.where(Task.status.in_(statuses))
    if experiment_id is not None:
        q = q.where(Task.experiment_id == experiment_id)
    if dataset_id is not None:
        q = q.where(Task.dataset_id == dataset_id)
    if search:
        q = q.where(or_(Task.name.contains(search), Task.source_name.contains(search)))
    if gpu_count is not None:
        q = q.where(Task.gpu_count == gpu_count)
    if created_by is not None:
        q = q.where(Task.created_by == created_by)
    if created_at_start:
        q = q.where(Task.created_at >= created_at_start)
    if created_at_end:
        end_val = created_at_end + " 23:59:59" if " " not in created_at_end else created_at_end
        q = q.where(Task.created_at <= end_val)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.offset((page - 1) * page_size).limit(page_size).order_by(_parse_task_sort(sort_by, sort_order))
    result = await db.execute(q)
    items = result.scalars().all()
    from app.models import TrainingRun
    real_task_ids = set((await db.scalars(select(TrainingRun.task_id).where(
        TrainingRun.task_id.in_([t.id for t in items])))).all()) if items else set()

    from app.models import TrainingExport
    export_map = {}
    if items:
        rows = (await db.execute(select(TrainingExport, TrainingRun.task_id).join(
            TrainingRun, TrainingExport.run_id == TrainingRun.id).where(
            TrainingRun.task_id.in_([t.id for t in items])).order_by(TrainingExport.id.desc()))).all()
        for export, tid in rows:
            export_map.setdefault(tid, {'id': export.id, 'status': export.status, 'model_id': export.model_id})
    creator_ids = {getattr(t, "created_by", None) for t in items if getattr(t, "created_by", None)}
    creator_map = {}
    if creator_ids:
        ur = await db.execute(select(User.id, User.username).where(User.id.in_(creator_ids)))
        creator_map = {r[0]: r[1] for r in ur.all()}
    dataset_ids = {t.dataset_id for t in items}
    dataset_ids.update(t.val_dataset_id for t in items if getattr(t, "val_dataset_id", None))
    dataset_map = {}
    if dataset_ids:
        ds_r = await db.execute(select(Dataset.id, Dataset.name).where(Dataset.id.in_(dataset_ids)))
        dataset_map = {r[0]: r[1] for r in ds_r.all()}
    exp_ids = {getattr(t, "experiment_id", None) for t in items if getattr(t, "experiment_id", None)}
    experiment_map = {}
    if exp_ids:
        ex_r = await db.execute(select(Experiment.id, Experiment.name).where(Experiment.id.in_(exp_ids)))
        experiment_map = {r[0]: r[1] for r in ex_r.all()}
    node_ids = {getattr(t, "assigned_node_id", None) for t in items if getattr(t, "assigned_node_id", None)}
    node_map = {}
    if node_ids:
        nr = await db.execute(select(ComputeNode.id, ComputeNode.name).where(ComputeNode.id.in_(node_ids)))
        node_map = {r[0]: r[1] for r in nr.all()}
    def _fmt_duration(sec):
        if sec is None or sec < 0:
            return None
        m, s = int(sec // 60), int(sec % 60)
        if m >= 60:
            h, m = m // 60, m % 60
            return f"{h}时{m}分{s}秒"
        return f"{m}分{s}秒"

    return {
        "items": [
            {
                'export': export_map.get(t.id),
                'training_backend': 'tinyllava' if t.id in real_task_ids else 'simulated',
                "id": t.id, "name": t.name, "source_name": t.source_name,
                "dataset_id": t.dataset_id, "dataset_name": dataset_map.get(t.dataset_id, "-"),
                "val_dataset_id": getattr(t, "val_dataset_id", None),
                "val_dataset_name": dataset_map.get(t.val_dataset_id, "-") if getattr(t, "val_dataset_id", None) else "-",
                "experiment_id": getattr(t, "experiment_id", None),
                "experiment_name": experiment_map.get(getattr(t, "experiment_id", None), "") or "",
                "gpu_count": t.gpu_count, "status": t.status, "progress": t.progress,
                "created_model_id": t.created_model_id,
                "training_duration_seconds": getattr(t, "training_duration_seconds", None),
                "training_duration_display": _fmt_duration(getattr(t, "training_duration_seconds", None)),
                "created_at": t.created_at.isoformat(),
                "created_by": getattr(t, "created_by", None),
                "created_by_username": creator_map.get(getattr(t, "created_by", None), "-"),
                "assigned_node_id": getattr(t, "assigned_node_id", None),
                "assigned_node_name": node_map.get(getattr(t, "assigned_node_id", None), "") or "",
                "assigned_gpu_indexes": _parse_int_list(getattr(t, "assigned_gpu_indexes", None)),
            }
            for t in items
        ],
        "total": total or 0,
    }


@router.get("/{task_id}")
async def get_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:view")),
):
    result = await db.execute(select(Task).where(Task.id == task_id))
    t = result.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(404, "任务不存在")
    loss_history = []
    try:
        loss_history = json.loads(t.loss_history or "[]")
    except Exception:
        pass
    creator_name = "-"
    if getattr(t, "created_by", None):
        ur = await db.execute(select(User.username).where(User.id == t.created_by))
        u = ur.scalar_one_or_none()
        if u:
            creator_name = u
    tc = {}
    try:
        tc = json.loads(t.training_config or "{}")
    except Exception:
        pass
    mlflow_metrics = {}
    try:
        mlflow_metrics = json.loads(getattr(t, "mlflow_metrics", None) or "{}")
    except Exception:
        pass

    def _fmt_duration(sec):
        if sec is None or sec < 0:
            return None
        m, s = int(sec // 60), int(sec % 60)
        if m >= 60:
            h, m = m // 60, m % 60
            return f"{h}时{m}分{s}秒"
        return f"{m}分{s}秒"

    dataset_name, val_dataset_name = "-", "-"
    if t.dataset_id:
        dr = await db.execute(select(Dataset.name).where(Dataset.id == t.dataset_id))
        dn = dr.scalar_one_or_none()
        dataset_name = dn if dn else "-"
    if getattr(t, "val_dataset_id", None):
        vr = await db.execute(select(Dataset.name).where(Dataset.id == t.val_dataset_id))
        vn = vr.scalar_one_or_none()
        val_dataset_name = vn if vn else "-"
    experiment_name = ""
    if getattr(t, "experiment_id", None):
        er = await db.execute(select(Experiment.name).where(Experiment.id == t.experiment_id))
        en = er.scalar_one_or_none()
        experiment_name = en or ""

    assigned_node_name = ""
    if getattr(t, "assigned_node_id", None):
        nr = await db.execute(select(ComputeNode.name).where(ComputeNode.id == t.assigned_node_id))
        nn = nr.scalar_one_or_none()
        assigned_node_name = nn or ""

    checkpoint_steps = []
    try:
        checkpoint_steps = json.loads(getattr(t, "checkpoint_steps", None) or "[]")
    except Exception:
        pass

    real_run = await real_training.latest_run(db, task_id)
    serving_export = await training_artifacts.latest_export(db, real_run.id) if real_run else None
    return {
        'export': {'id': serving_export.id, 'attempt': serving_export.attempt,
                   'status': serving_export.status, 'model_id': serving_export.model_id,
                   'error_message': serving_export.error_message,
                   'failure_stage': serving_export.failure_stage} if serving_export else None,
        'training_backend': 'tinyllava' if real_run else 'simulated',
        'run': {'id': real_run.id, 'attempt': real_run.attempt, 'status': real_run.status,
                'output_path': real_run.output_path, 'failure_stage': real_run.failure_stage,
                'exit_code': real_run.exit_code} if real_run else None,
        "id": t.id, "name": t.name, "source_name": t.source_name,
        "base_model_id": t.base_model_id, "parent_model_id": t.parent_model_id,
        "dataset_id": t.dataset_id, "dataset_name": dataset_name,
        "val_dataset_id": getattr(t, "val_dataset_id", None), "val_dataset_name": val_dataset_name,
        "experiment_id": getattr(t, "experiment_id", None), "experiment_name": experiment_name,
        "gpu_count": t.gpu_count, "status": t.status, "progress": t.progress,
        "training_config": tc,
        "script_command": getattr(t, "script_command", None) or "",
        "loss_history": loss_history, "mlflow_metrics": mlflow_metrics,
        "logs": t.logs or "", "error_message": t.error_message,
        "created_model_id": t.created_model_id,
        "training_duration_seconds": getattr(t, "training_duration_seconds", None),
        "training_duration_display": _fmt_duration(getattr(t, "training_duration_seconds", None)),
        "checkpoint_steps": checkpoint_steps,
        "best_checkpoint_step": getattr(t, "best_checkpoint_step", None),
        "early_stopped_at_step": getattr(t, "early_stopped_at_step", None),
        "created_at": t.created_at.isoformat(),
        "created_by": getattr(t, "created_by", None),
        "created_by_username": creator_name,
        "assigned_node_id": getattr(t, "assigned_node_id", None),
        "assigned_node_name": assigned_node_name,
        "assigned_gpu_indexes": _parse_int_list(getattr(t, "assigned_gpu_indexes", None)),
    }


@router.get("/{task_id}/checkpoints")
async def get_task_checkpoints(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:view")),
):
    """返回该任务的 checkpoint 步数列表及最佳步数，供评估时选择"""
    result = await db.execute(select(Task).where(Task.id == task_id))
    t = result.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(404, "任务不存在")
    try:
        steps = json.loads(getattr(t, "checkpoint_steps", None) or "[]")
    except Exception:
        steps = []
    run=await real_training.latest_run(db,task_id)
    return {
        'resumable_steps':real_training.resumable_checkpoints(run) if run else [],
        "checkpoint_steps": steps,
        "best_checkpoint_step": getattr(t, "best_checkpoint_step", None),
    }


@router.post("/{task_id}/checkpoint/{step}/download-ticket")
async def create_checkpoint_download_ticket(
    task_id: int,
    step: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:view")),
):
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(task, "created_by", None) != current.id:
        raise HTTPException(404, "任务不存在")
    ticket = create_download_ticket(
        current.username,
        "checkpoint",
        task_id=task_id,
        step=step,
    )
    return {"ticket": ticket}


@router.get("/{task_id}/checkpoint/{step}/download-browser")
async def download_checkpoint_in_browser(
    task_id: int,
    step: int,
    ticket: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    username = verify_download_ticket(
        ticket,
        "checkpoint",
        task_id=task_id,
        step=step,
    )
    if not username:
        raise HTTPException(401, "下载链接无效或已过期")
    current = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if not current:
        raise HTTPException(401, "下载用户不存在")
    return await download_task_checkpoint(task_id, step, db, current)


@router.get("/{task_id}/checkpoint/{step}/download")
async def download_task_checkpoint(
    task_id: int,
    step: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:view")),
):
    """下载指定步数的 checkpoint 目录（打包为 zip）"""
    result = await db.execute(select(Task).where(Task.id == task_id))
    t = result.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(404, "任务不存在")
    real_run = await real_training.latest_run(db, task_id)
    if real_run:
        from pathlib import Path
        import tempfile
        import asyncio
        from fastapi.responses import FileResponse
        from starlette.background import BackgroundTask
        checkpoint = Path(real_run.output_path) / 'output' / 'adapter' / f'checkpoint-{step}'
        if step < 0 or not checkpoint.is_dir():
            raise HTTPException(404, 'Checkpoint not found')
        if real_run.status in real_training.ACTIVE:
            raise HTTPException(409, 'Wait until the attempt ends before downloading checkpoints')
        # 使用系统/TMPDIR 配置的可写临时目录。训练产物根目录通常只允许 worker 写入，
        # API 进程直接在其根目录创建 zip 会触发 PermissionError。
        handle, archive = tempfile.mkstemp(suffix='.zip')
        os.close(handle)
        def pack():
            with zipfile.ZipFile(archive, 'w', zipfile.ZIP_STORED) as z:
                for path in checkpoint.rglob('*'):
                    if path.is_file():
                        z.write(path, str(path.relative_to(checkpoint.parent)))
        try:
            await asyncio.to_thread(pack)
        except Exception:
            os.unlink(archive)
            raise
        return FileResponse(archive, filename=f'checkpoint-{step}.zip',
                            background=BackgroundTask(os.unlink, archive))
    checkpoint_dir = os.path.join(settings.MODELS_DIR, f"task_{task_id}", f"checkpoint-{step}")
    if not os.path.isdir(checkpoint_dir):
        raise HTTPException(404, f"checkpoint-{step} 不存在")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(checkpoint_dir):
            for f in files:
                path = os.path.join(root, f)
                arcname = os.path.join(f"checkpoint-{step}", os.path.relpath(path, checkpoint_dir))
                zf.write(path, arcname)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="checkpoint-{step}.zip"'},
    )


@router.post("")
async def create_task(
    data: TaskCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:create")),
):
    if settings.TRAINING_BACKEND == 'tinyllava':
        task = await real_training.enqueue(db, data, current)
        await log_audit(db, 'task', 'create', user_id=current.id, username=current.username,
                        target_id=task.id, detail=task.name, ip=get_client_ip(request))
        await db.commit()
        return {'id': task.id, 'name': task.name, 'status': task.status,
                'assigned_node_id': task.assigned_node_id,
                'assigned_gpu_indexes': _parse_int_list(task.assigned_gpu_indexes)}
    if data.source_type not in ("base", "finetuned"):
        raise HTTPException(400, "source_type 必须为 base 或 finetuned")
    source_name = ""
    if data.source_type == "base":
        r = await db.execute(select(BaseModelRecord).where(BaseModelRecord.id == data.source_id))
        b = r.scalar_one_or_none()
        if not b:
            raise HTTPException(404, "基础模型不存在")
        source_name = b.name
        vendor = 'ascend' if b.hardware_type == 'ascend' else 'nvidia'
    else:
        r = await db.execute(select(FinetunedModel).where(FinetunedModel.id == data.source_id))
        m = r.scalar_one_or_none()
        if not m:
            raise HTTPException(404, "微调模型不存在")
        source_name = f"{m.name} ({m.version})"
        vendor = 'ascend' if m.hardware_type == 'ascend' else 'nvidia'
    cfg = validate_training_config(data.training_config)
    if data.val_dataset_id and data.val_dataset_id == data.dataset_id:
        raise HTTPException(400, "验证集不能与训练集相同")
    # 获取数据集路径、模型路径用于生成脚本
    ds_r = await db.execute(select(Dataset).where(Dataset.id == data.dataset_id))
    ds = ds_r.scalar_one_or_none()
    dataset_path = ds.file_path if ds else f"{settings.UPLOAD_DIR}/dataset_{data.dataset_id}.json"
    val_dataset_path = None
    if data.val_dataset_id:
        val_r = await db.execute(select(Dataset).where(Dataset.id == data.val_dataset_id))
        val_ds = val_r.scalar_one_or_none()
        if val_ds:
            val_dataset_path = val_ds.file_path
    if data.source_type == "base":
        b_r = await db.execute(select(BaseModelRecord).where(BaseModelRecord.id == data.source_id))
        b = b_r.scalar_one_or_none()
        model_path = b.source_path if b else "unknown"
    else:
        m_r = await db.execute(select(FinetunedModel).where(FinetunedModel.id == data.source_id))
        m = m_r.scalar_one_or_none()
        model_path = m.path if m and m.path else f"{settings.MODELS_DIR}/finetuned_{data.source_id}"
    output_dir = f"{settings.MODELS_DIR}/task_{{task_id}}"
    script_cmd = ""
    try:
        script_cmd = generate_training_script(
            task_id=0,
            model_path=model_path,
            model_name=source_name,
            dataset_path=dataset_path,
            output_dir=output_dir.replace("{task_id}", "TASK_ID"),
            training_config=cfg,
            gpu_count=data.gpu_count,
            val_dataset_path=val_dataset_path,
        )
    except Exception:
        pass
    requested_gpu_indexes: list[int] = []
    if getattr(data, "assigned_gpu_indexes", None):
        seen = set()
        for idx in data.assigned_gpu_indexes:
            try:
                v = int(idx)
            except (TypeError, ValueError):
                continue
            if v < 0 or v in seen:
                continue
            seen.add(v)
            requested_gpu_indexes.append(v)
        if requested_gpu_indexes and not getattr(data, "assigned_node_id", None):
            raise HTTPException(400, "选择具体 GPU 时必须先指定算力节点")
        if requested_gpu_indexes and len(requested_gpu_indexes) != data.gpu_count:
            raise HTTPException(400, f"已选 {len(requested_gpu_indexes)} 张 GPU 与 GPU 数量 {data.gpu_count} 不一致")

    task = Task(
        name=data.name,
        base_model_id=data.source_id if data.source_type == "base" else None,
        parent_model_id=data.source_id if data.source_type == "finetuned" else None,
        source_name=source_name,
        experiment_id=getattr(data, "experiment_id", None),
        dataset_id=data.dataset_id,
        val_dataset_id=data.val_dataset_id,
        gpu_count=data.gpu_count,
        training_config=json.dumps(cfg),
        script_command=script_cmd,
        created_by=current.id,
    )
    db.add(task)
    await db.flush()
    # 算力调度：指定节点或自动分配
    node = None
    if getattr(data, "assigned_node_id", None):
        rn = await db.execute(select(ComputeNode).where(ComputeNode.id == data.assigned_node_id, ComputeNode.status == "online"))
        node = rn.scalar_one_or_none()
        if node and (node.vendor or "nvidia") != vendor:
            raise HTTPException(400, "所选节点厂商与模型硬件类型不匹配")
        if node and (node.device_count or 0) < data.gpu_count:
            node = None
    if node is None:
        if requested_gpu_indexes:
            raise HTTPException(400, "所选算力节点不可用或卡数不足")
        node = await find_node_for_task(db, gpu_count=data.gpu_count, vendor=vendor)
    await assign_task_to_node(db, task, node)
    if node and requested_gpu_indexes:
        valid_max = (node.device_count or 0) - 1
        for idx in requested_gpu_indexes:
            if valid_max >= 0 and idx > valid_max:
                raise HTTPException(400, f"GPU 索引 {idx} 越界，节点 {node.name} 共 {node.device_count or 0} 卡")
        task.assigned_gpu_indexes = json.dumps(sorted(requested_gpu_indexes))
    elif node:
        from app.api.compute_nodes import _collect_node_usage
        usage = await _collect_node_usage(db, [node.id])
        picked = []
        for t in usage.get(node.id, {}).get("tasks") or []:
            if t.get("id") == task.id:
                picked = list(t.get("gpu_indexes") or [])
                break
        task.assigned_gpu_indexes = json.dumps(picked)
    else:
        task.assigned_gpu_indexes = "[]"
    await db.commit()
    await db.commit()
    await db.refresh(task)
    task_id = task.id
    if script_cmd:
        script_cmd = script_cmd.replace("TASK_ID", str(task_id))
        await db.execute(update(Task).where(Task.id == task_id).values(script_command=script_cmd))
        await db.commit()
    await log_audit(db, "task", "create", user_id=current.id, username=getattr(current, "username", ""), target_id=task_id, detail=task.name, ip=get_client_ip(request))
    await db.commit()
    TrainingSimulator.start_task(task_id, _update_task_callback)
    node_name = None
    if task.assigned_node_id:
        rn = await db.execute(select(ComputeNode.name).where(ComputeNode.id == task.assigned_node_id))
        nn = rn.scalar_one_or_none()
        node_name = nn if nn else None
    return {
        "id": task_id,
        "name": task.name,
        "status": "pending",
        "assigned_node_id": task.assigned_node_id,
        "assigned_node_name": node_name,
        "assigned_gpu_indexes": _parse_int_list(task.assigned_gpu_indexes),
    }


@router.post("/{task_id}/stop")
async def stop_task(
    task_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:stop")),
):
    result = await db.execute(select(Task).where(Task.id == task_id))
    t = result.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    run = await real_training.latest_run(db, task_id)
    if run:
        await log_audit(db, 'task', 'stop', user_id=current.id, username=current.username,
                        target_id=task_id, detail=t.name, ip=get_client_ip(request))
        await real_training.request_stop(db, t, run)
        return {'message': 'Stop requested', 'status': t.status}
    if t.status != "running":
        raise HTTPException(400, "只能停止运行中的任务")
    await log_audit(db, "task", "stop", user_id=current.id, username=getattr(current, "username", ""), target_id=task_id, detail=t.name, ip=get_client_ip(request))
    await db.commit()
    TrainingSimulator.stop_task(task_id)
    return {"message": "已发送停止请求"}


@router.post("/{task_id}/retry")
async def retry_task(
    task_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:create")),
):
    """重试失败的任务：重置状态并重新启动训练"""
    result = await db.execute(select(Task).where(Task.id == task_id))
    t = result.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    run = await real_training.latest_run(db, task_id)
    if run:
        await log_audit(db, 'task', 'retry', user_id=current.id, username=current.username,
                        target_id=task_id, detail=t.name, ip=get_client_ip(request))
        await real_training.retry(db, t, run)
        return {'message': 'New attempt queued', 'status': t.status}
    if t.status != "failed":
        raise HTTPException(400, "只能重试失败状态的任务")
    await db.execute(
        update(Task)
        .where(Task.id == task_id)
        .values(
            status="pending",
            progress=0.0,
            loss_history="[]",
            logs="",
            error_message="",
            created_model_id=None,
            mlflow_metrics="{}",
            checkpoint_steps="[]",
            best_checkpoint_step=None,
            early_stopped_at_step=None,
        )
    )
    await db.commit()
    await log_audit(db, "task", "retry", user_id=current.id, username=getattr(current, "username", ""), target_id=task_id, detail=t.name, ip=get_client_ip(request))
    await db.commit()
    TrainingSimulator.start_task(task_id, _update_task_callback)
    return {"message": "已重新启动任务", "status": "pending"}


@router.delete("/{task_id}")
async def delete_task(
    task_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("task:delete")),
):
    result = await db.execute(select(Task).where(Task.id == task_id))
    t = result.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    run = await real_training.latest_run(db, task_id)
    if run:
        raise HTTPException(400, 'Real training attempts are retained for audit; cancel an active task instead')
    if t.status not in ("pending", "failed"):
        raise HTTPException(400, "只能删除 pending 或 failed 状态的任务")
    name = t.name
    await db.delete(t)
    await log_audit(db, "task", "delete", user_id=current.id, username=getattr(current, "username", ""), target_id=task_id, detail=name, ip=get_client_ip(request))
    await db.commit()
    return {"message": "删除成功"}


@router.get('/{task_id}/runs')
async def list_training_runs(task_id: int, db: AsyncSession = Depends(get_db),
                             current: User = Depends(require_permission('task:view'))):
    from app.models import TrainingRun
    task = await db.get(Task, task_id)
    scope = await get_user_data_scope(db, current)
    if not task or (scope == 'own' and task.created_by != current.id):
        raise HTTPException(404, 'Task not found')
    runs = (await db.scalars(select(TrainingRun).where(TrainingRun.task_id == task_id)
                            .order_by(TrainingRun.attempt.desc()))).all()
    return [{'id': run.id, 'attempt': run.attempt, 'status': run.status,
             'gpu_index': run.gpu_index, 'failure_stage': run.failure_stage,
             'exit_code': run.exit_code, 'heartbeat': run.heartbeat} for run in runs]


@router.get('/{task_id}/runs/{run_id}/logs')
async def get_training_logs(task_id: int, run_id: int, offset: int = Query(0, ge=0),
                            db: AsyncSession = Depends(get_db),
                            current: User = Depends(require_permission('task:view'))):
    from pathlib import Path
    from app.models import TrainingRun
    task = await db.get(Task, task_id)
    scope = await get_user_data_scope(db, current)
    if not task or (scope == 'own' and task.created_by != current.id):
        raise HTTPException(404, 'Task not found')
    run = await db.get(TrainingRun, run_id)
    if not run or run.task_id != task_id:
        raise HTTPException(404, 'Run not found')
    path = Path(run.output_path) / 'stdout.log'
    if not path.exists():
        return {'text': '', 'next_offset': offset}
    with path.open('rb') as stream:
        stream.seek(offset)
        chunk = stream.read(65536)
        return {'text': chunk.decode('utf-8', errors='replace'), 'next_offset': stream.tell()}


async def _owned_training_task(db, current, task_id):
    task = await db.get(Task, task_id)
    scope = await get_user_data_scope(db, current)
    if not task or (scope == 'own' and task.created_by != current.id):
        raise HTTPException(404, 'Task not found')
    return task


@router.post('/{task_id}/export')
async def export_training_model(task_id: int, request: Request, db: AsyncSession = Depends(get_db),
                                 current: User = Depends(require_permission('task:create'))):
    await _owned_training_task(db, current, task_id)
    run = await real_training.latest_run(db, task_id)
    if not run:
        raise HTTPException(400, 'Only real training artifacts can be exported')
    export = await training_artifacts.enqueue_export(db, run)
    await log_audit(db, 'task', 'export', user_id=current.id, username=current.username,
                    target_id=task_id, detail=f'Export attempt {export.attempt}', ip=get_client_ip(request))
    await db.commit()
    return {'id': export.id, 'attempt': export.attempt, 'status': export.status, 'model_id': export.model_id}


@router.get('/{task_id}/exports')
async def list_model_exports(task_id: int, db: AsyncSession = Depends(get_db),
                             current: User = Depends(require_permission('task:view'))):
    from app.models import TrainingRun, TrainingExport
    await _owned_training_task(db,current,task_id)
    exports=(await db.scalars(select(TrainingExport).join(TrainingRun,TrainingExport.run_id==TrainingRun.id)
        .where(TrainingRun.task_id==task_id).order_by(TrainingExport.id.desc()))).all()
    return [{'id':e.id,'run_id':e.run_id,'attempt':e.attempt,'status':e.status,
             'model_id':e.model_id,'error_message':e.error_message,'failure_stage':e.failure_stage} for e in exports]


@router.post('/{task_id}/exports/{export_id}/stop')
async def stop_model_export(task_id: int, export_id: int, request: Request,
                             db: AsyncSession = Depends(get_db),
                             current: User = Depends(require_permission('task:stop'))):
    from app.models import TrainingRun, TrainingExport
    await _owned_training_task(db,current,task_id)
    export=await db.get(TrainingExport,export_id)
    run=await db.get(TrainingRun,export.run_id) if export else None
    if not run or run.task_id != task_id:
        raise HTTPException(404,'Export not found')
    await log_audit(db,'task','stop',user_id=current.id,username=current.username,
                    target_id=task_id,detail=f'Stop export {export_id}',ip=get_client_ip(request))
    await training_artifacts.cancel_export(db,export)
    return {'message':'Export cancellation requested'}


@router.get('/{task_id}/exports/{export_id}/logs')
async def get_export_logs(task_id: int, export_id: int, offset: int = Query(0,ge=0),
                           db: AsyncSession = Depends(get_db),
                           current: User = Depends(require_permission('task:view'))):
    from pathlib import Path
    from app.models import TrainingRun, TrainingExport
    await _owned_training_task(db,current,task_id)
    export=await db.get(TrainingExport,export_id)
    run=await db.get(TrainingRun,export.run_id) if export else None
    if not run or run.task_id != task_id:
        raise HTTPException(404,'Export not found')
    path=Path(export.output_path)/'stdout.log'
    if not path.exists(): return {'text':'','next_offset':offset}
    with path.open('rb') as stream:
        stream.seek(offset); chunk=stream.read(65536)
        return {'text':chunk.decode('utf-8',errors='replace'),'next_offset':stream.tell()}


@router.post('/{task_id}/resume/{step}')
async def resume_task(task_id: int, step: int, request: Request,
                      db: AsyncSession=Depends(get_db),
                      current: User=Depends(require_permission('task:create'))):
    task=await db.get(Task,task_id)
    scope=await get_user_data_scope(db,current)
    if not task or (scope=='own' and task.created_by!=current.id):
        raise HTTPException(404,'Task not found')
    run=await real_training.latest_run(db,task_id)
    if not run: raise HTTPException(400,'Only real training supports checkpoint resume')
    await log_audit(db,'task','resume',user_id=current.id,username=current.username,
                    target_id=task_id,detail=f'checkpoint {step}',ip=get_client_ip(request))
    await real_training.resume(db,task,run,step)
    return {'message':'Checkpoint resume queued'}
