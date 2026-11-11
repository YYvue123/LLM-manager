"""多模型对比评估 API：逐条追溯、LLM 裁判（Mock）、人工评审、报告导出"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime
from typing import Any, Literal

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, exists, delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.api.deps import require_permission
from app.models import User, Dataset, FinetunedModel, RemoteLlmConfig
from app.models.comparative_eval import (
    EvalTask,
    EvalSample,
    EvalOutput,
    EvalMetric,
    EvalJudgement,
    EvalHumanReview,
    EvalSummary,
)
from app.services.comparative_eval_service import (
    BASELINE,
    FINETUNED,
    REFERENCE,
    AXIS_BASELINE_FINETUNED,
    AXIS_FINETUNED_REFERENCE,
    AXIS_BASELINE_REFERENCE,
    aggregate_human_review_metrics_sample_equal,
    parse_json_field,
    recompute_summary,
)
from app.services.comparative_eval_service import seed_demo_comparative_eval_if_empty
from app.services.comparative_eval_ingest import ingest_dataset_into_task, build_mock_three_judgements
from app.services.rbac import get_user_data_scope, dataset_visible_under_data_scope

logger = logging.getLogger(__name__)

router = APIRouter()

TASK_STATUS_READY = "ready"
TASK_STATUS_INGESTING = "ingesting"
TASK_STATUS_FAILED = "failed"

FilterLiteral = Literal["all", "finetuned_lost", "high_error", "unreviewed", "bad_cases"]

JUDGE_AXIS_LABELS: dict[str, str] = {
    AXIS_BASELINE_FINETUNED: "基线 vs 待评估微调",
    AXIS_FINETUNED_REFERENCE: "待评估微调 vs Ground Truth（参考答案）",
    AXIS_BASELINE_REFERENCE: "基线 vs Ground Truth（参考答案）",
}


def _axis_is_main_pair():
    return or_(
        EvalJudgement.axis == AXIS_BASELINE_FINETUNED,
        EvalJudgement.axis.is_(None),
    )

ERROR_TYPE_OPTIONS = [
    "",
    "hallucination",
    "incomplete",
    "safety",
    "off_topic",
    "format_error",
    "multimodal_grounding",
    "none",
]


def _iso(dt: Any) -> str | None:
    if dt is None:
        return None
    if hasattr(dt, "isoformat"):
        return dt.isoformat()
    return str(dt)


class IngestConfigBody(BaseModel):
    """从数据集文件解析样本时的字段映射与条数限制。"""

    prompt_field: str = "instruction"
    target_field: str = "output"
    image_field: str | None = None
    max_samples: int = Field(100, ge=1, le=500)
    default_category: str | None = None
    seed: int = 42
    finetuned_seed: int = 43
    metrics: list[str] = Field(
        default_factory=lambda: ["bleu", "rouge", "accuracy", "exact_match"]
    )
    run_mock_inference: bool = True


class TaskCreateBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str = ""
    model_names: list[str] = Field(default_factory=lambda: [BASELINE, FINETUNED])
    dataset_id: int | None = None
    # 默认基线为「远程大模型」：不要填 baseline_model_id；填了则表示基线也用平台内某条微调模型记录
    baseline_model_id: int | None = None
    finetuned_model_id: int | None = None
    remote_llm_config_id: int | None = Field(None, description="已保存的 OpenAI 兼容远程配置")
    remote_reference_label: str | None = Field(
        None, description="远程基线展示名，如 GPT-4o；不填则用默认文案"
    )
    remote_reference_config: dict | None = Field(
        None, description="预留：provider、model、base_url 等，接入真实 API 时使用"
    )
    ingest: IngestConfigBody | None = None


class IngestFromDatasetBody(BaseModel):
    dataset_id: int
    ingest: IngestConfigBody | None = None
    baseline_model_id: int | None = None
    finetuned_model_id: int | None = None
    remote_llm_config_id: int | None = None
    remote_reference_label: str | None = None
    remote_reference_config: dict | None = None


class HumanReviewBody(BaseModel):
    preferred_model: str = Field(..., description="baseline | finetuned | tie")
    score: int | None = Field(None, ge=1, le=5)
    error_type: str | None = None
    comment: str = ""


class MockJudgeBody(BaseModel):
    sample_ids: list[str] | None = None
    replace_existing: bool = True


class RemoteLlmConfigCreateBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    base_url: str = Field(default="https://api.openai.com/v1", max_length=500)
    api_key: str = ""
    model: str = Field(default="gpt-4o-mini", max_length=128)
    extra_headers: dict[str, str] | None = None


class RemoteLlmConfigUpdateBody(BaseModel):
    name: str | None = Field(None, max_length=128)
    base_url: str | None = Field(None, max_length=500)
    api_key: str | None = None
    model: str | None = Field(None, max_length=128)
    extra_headers: dict[str, str] | None = None


def _task_model_names(task: EvalTask) -> list[str]:
    raw = parse_json_field(task.model_names_json, [BASELINE, FINETUNED])
    return raw if isinstance(raw, list) and raw else [BASELINE, FINETUNED]


async def _assert_dataset_readable(db: AsyncSession, dataset_id: int, user: User) -> Dataset:
    import os

    r = await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    d = r.scalar_one_or_none()
    if not d:
        raise HTTPException(404, "数据集不存在")
    scope = await get_user_data_scope(db, user)
    if not dataset_visible_under_data_scope(getattr(d, "created_by", None), user.id, scope):
        raise HTTPException(404, "数据集不存在")
    if not os.path.exists(d.file_path):
        raise HTTPException(400, "数据集文件不存在或已被删除")
    return d


async def _assert_model_readable(db: AsyncSession, model_id: int | None, user: User) -> None:
    if model_id is None:
        return
    r = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = r.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, user)
    if scope == "own" and getattr(m, "created_by", None) != user.id:
        raise HTTPException(404, "微调模型不存在")


async def run_comparative_eval_ingest_job(
    task_id: str,
    file_path: str,
    ingest_dump: dict[str, Any],
    run_mock: bool,
    dataset_id: int,
) -> None:
    """后台灌入：新建任务并选数据集时异步执行，避免长时间阻塞 HTTP。"""
    from app.database import async_session

    async with async_session() as db:
        try:
            tr = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
            t = tr.scalar_one_or_none()
            if not t or t.status != TASK_STATUS_INGESTING:
                return
            t.runner_pid = os.getpid()
            await db.commit()
            result = await ingest_dataset_into_task(
                db,
                task_id=task_id,
                file_path=file_path,
                ingest=ingest_dump,
                run_mock_inference=run_mock,
                dataset_id=dataset_id,
            )
            await db.refresh(t)
            if result.get("stopped") or t.status != TASK_STATUS_INGESTING:
                t.runner_pid = None
                await db.commit()
                return
            if result.get("ok"):
                t.status = TASK_STATUS_READY
                t.status_message = None
                t.runner_pid = None
                mode = result.get("inference_mode")
                if mode:
                    cfg = parse_json_field(t.ingest_config_json, {})
                    cfg["inference_mode"] = mode
                    t.ingest_config_json = json.dumps(cfg, ensure_ascii=False)
            else:
                t.status = TASK_STATUS_FAILED
                t.status_message = str(result.get("error") or "灌入失败")[:2000]
                t.runner_pid = None
            await db.commit()
        except Exception as e:
            logger.exception("对比评估后台灌入失败 task_id=%s", task_id)
            await db.rollback()
            try:
                async with async_session() as db2:
                    tr = await db2.execute(select(EvalTask).where(EvalTask.id == task_id))
                    t = tr.scalar_one_or_none()
                    if t and t.status == TASK_STATUS_INGESTING:
                        t.status = TASK_STATUS_FAILED
                        t.status_message = str(e)[:2000]
                        t.runner_pid = None
                        await db2.commit()
                    elif t and t.runner_pid:
                        t.runner_pid = None
                        await db2.commit()
            except Exception as e2:
                logger.exception("对比评估后台灌入失败后写状态仍失败 task_id=%s err=%s", task_id, e2)


async def _dual_output_sample_count(
    db: AsyncSession, task_id: str, model_names: list[str]
) -> int:
    """已具备 baseline+finetuned 两路输出的样本数（用于列表展示 Mock/推理就绪进度）。"""
    if len(model_names) < 2:
        return 0
    a, b = model_names[0], model_names[1]
    ob = exists().where(
        EvalOutput.sample_id == EvalSample.id,
        EvalOutput.model_name == a,
    )
    of = exists().where(
        EvalOutput.sample_id == EvalSample.id,
        EvalOutput.model_name == b,
    )
    cnt = await db.execute(
        select(func.count())
        .select_from(EvalSample)
        .where(EvalSample.task_id == task_id, ob, of)
    )
    return int(cnt.scalar() or 0)


async def _task_baseline_fields(db: AsyncSession, t: EvalTask) -> dict[str, Any]:
    """列表/详情/报告统一的基线展示：已选远程配置时优先「配置名 · API model」，而非占位 Mock 文案。"""
    baseline_local_name = None
    if t.baseline_model_id:
        br = await db.execute(select(FinetunedModel.name).where(FinetunedModel.id == t.baseline_model_id))
        baseline_local_name = br.scalar_one_or_none()
    remote_cfg_name = None
    remote_cfg_model: str | None = None
    rlc_id = getattr(t, "remote_llm_config_id", None)
    if rlc_id:
        cr = await db.execute(
            select(RemoteLlmConfig.name, RemoteLlmConfig.model).where(RemoteLlmConfig.id == rlc_id)
        )
        row = cr.one_or_none()
        if row:
            remote_cfg_name = row[0]
            remote_cfg_model = (row[1] or "").strip() or None
    raw_lbl = (getattr(t, "remote_reference_label", None) or "").strip()

    if t.baseline_model_id:
        baseline_display_name = baseline_local_name or f"平台微调 #{t.baseline_model_id}"
    elif rlc_id and remote_cfg_name:
        cfg_nm = str(remote_cfg_name).strip()
        mm = (remote_cfg_model or "").strip()
        # 配置名与 API model 常相同，避免「A · A」重复展示
        if mm and mm.casefold() != cfg_nm.casefold():
            baseline_display_name = f"{cfg_nm} · {mm}"
        else:
            baseline_display_name = cfg_nm
    elif raw_lbl:
        baseline_display_name = raw_lbl
    else:
        baseline_display_name = "远程大模型 (Mock)"

    return {
        "baseline_display_name": baseline_display_name,
        "baseline_is_remote_llm": t.baseline_model_id is None,
        "baseline_model_name": baseline_local_name,
        "remote_reference_label": raw_lbl if raw_lbl else "远程大模型 (Mock)",
        "remote_llm_config_id": rlc_id,
        "remote_llm_config_name": remote_cfg_name,
        "remote_llm_model": remote_cfg_model,
    }


async def _enrich_task_row(
    db: AsyncSession,
    t: EvalTask,
    *,
    n_samples: int,
    n_reviewed: int,
) -> dict[str, Any]:
    dataset_name = None
    if t.dataset_id:
        dr = await db.execute(select(Dataset.name).where(Dataset.id == t.dataset_id))
        dataset_name = dr.scalar_one_or_none()
    finetuned_name = None
    if t.finetuned_model_id:
        fr = await db.execute(select(FinetunedModel.name).where(FinetunedModel.id == t.finetuned_model_id))
        finetuned_name = fr.scalar_one_or_none()
    bf = await _task_baseline_fields(db, t)
    names = _task_model_names(t)
    dual_n = await _dual_output_sample_count(db, t.id, names)
    st = (getattr(t, "status", None) or TASK_STATUS_READY).strip() or TASK_STATUS_READY
    mock_prog = round(dual_n / n_samples, 4) if n_samples else None
    return {
        "id": t.id,
        "name": t.name,
        "description": t.description,
        "created_at": _iso(t.created_at),
        "model_names": names,
        "status": st,
        "status_message": getattr(t, "status_message", None),
        "sample_count": n_samples,
        "dual_output_sample_count": dual_n,
        "mock_pipeline_progress": mock_prog,
        "reviewed_sample_count": n_reviewed,
        "review_progress": round(n_reviewed / n_samples, 4) if n_samples else 0.0,
        "dataset_id": t.dataset_id,
        "dataset_name": dataset_name,
        "baseline_model_id": t.baseline_model_id,
        "baseline_model_name": bf["baseline_model_name"],
        "baseline_is_remote_llm": bf["baseline_is_remote_llm"],
        "baseline_display_name": bf["baseline_display_name"],
        "remote_reference_label": bf["remote_reference_label"],
        "remote_llm_config_id": bf["remote_llm_config_id"],
        "remote_llm_config_name": bf["remote_llm_config_name"],
        "remote_llm_model": bf["remote_llm_model"],
        "remote_reference_config": parse_json_field(getattr(t, "remote_reference_config_json", None) or "{}", {}),
        "finetuned_model_id": t.finetuned_model_id,
        "finetuned_model_name": finetuned_name,
        "ingest_config": parse_json_field(t.ingest_config_json, {}),
        "created_by": t.created_by,
    }


async def _ensure_demo_seeded(db: AsyncSession) -> None:
    await seed_demo_comparative_eval_if_empty(db)


def _sample_filter_clause(filter_: FilterLiteral):
    j_lost = exists().where(
        EvalJudgement.sample_id == EvalSample.id,
        EvalJudgement.model_a == BASELINE,
        EvalJudgement.model_b == FINETUNED,
        EvalJudgement.winner == "A",
        _axis_is_main_pair(),
    )
    j_bad_human = exists().where(
        EvalHumanReview.sample_id == EvalSample.id,
        or_(
            EvalHumanReview.score.is_not(None),
            EvalHumanReview.error_type.is_not(None),
        ),
        or_(
            EvalHumanReview.score <= 2,
            EvalHumanReview.error_type.in_(["hallucination", "safety"]),
        ),
    )
    no_review = ~exists().where(EvalHumanReview.sample_id == EvalSample.id)

    if filter_ == "all":
        return None
    if filter_ == "finetuned_lost":
        return j_lost
    if filter_ == "high_error":
        return j_bad_human
    if filter_ == "unreviewed":
        return no_review
    if filter_ == "bad_cases":
        return or_(j_lost, j_bad_human)
    return None


@router.get("/meta")
async def comparative_eval_meta(
    current: User = Depends(require_permission("model:comparative_eval")),
):
    """前端常量：错误类型、模态说明等。"""
    return {
        "error_types": ERROR_TYPE_OPTIONS,
        "task_status_labels": {
            TASK_STATUS_READY: "就绪",
            TASK_STATUS_INGESTING: "灌入/推理中",
            TASK_STATUS_FAILED: "失败",
        },
        "model_roles": [BASELINE, FINETUNED, REFERENCE],
        "modalities": ["text", "image", "audio", "video", "image+audio", "image+audio+video", "text_image", "text_video"],
        "pairwise_winner_codes": ["A", "B", "tie"],
        "judge_axes": [
            {"value": AXIS_BASELINE_FINETUNED, "label": JUDGE_AXIS_LABELS[AXIS_BASELINE_FINETUNED]},
            {"value": AXIS_FINETUNED_REFERENCE, "label": JUDGE_AXIS_LABELS[AXIS_FINETUNED_REFERENCE]},
            {"value": AXIS_BASELINE_REFERENCE, "label": JUDGE_AXIS_LABELS[AXIS_BASELINE_REFERENCE]},
        ],
    }


@router.get("/tasks")
async def list_tasks(
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
    status: str | None = Query(None, description="ready | ingesting | failed"),
    dataset_id: int | None = Query(None, description="绑定数据集 id"),
    q: str | None = Query(None, max_length=200, description="任务名称模糊匹配"),
):
    await _ensure_demo_seeded(db)
    stmt = select(EvalTask).order_by(EvalTask.created_at.desc())
    if status and status.strip():
        st = status.strip().lower()
        if st not in (TASK_STATUS_READY, TASK_STATUS_INGESTING, TASK_STATUS_FAILED):
            raise HTTPException(400, "status 须为 ready、ingesting 或 failed")
        stmt = stmt.where(EvalTask.status == st)
    if dataset_id is not None:
        stmt = stmt.where(EvalTask.dataset_id == dataset_id)
    if q and q.strip():
        stmt = stmt.where(EvalTask.name.contains(q.strip()))
    r = await db.execute(stmt)
    tasks = list(r.scalars().all())
    out = []
    for t in tasks:
        cnt = await db.execute(select(func.count()).select_from(EvalSample).where(EvalSample.task_id == t.id))
        n_samples = cnt.scalar() or 0
        rc = await db.execute(
            select(func.count(func.distinct(EvalHumanReview.sample_id))).where(
                EvalHumanReview.sample_id.in_(select(EvalSample.id).where(EvalSample.task_id == t.id))
            )
        )
        n_reviewed = rc.scalar() or 0
        out.append(
            await _enrich_task_row(
                db, t, n_samples=n_samples, n_reviewed=n_reviewed
            )
        )
    return {"items": out}


@router.delete("/tasks/{task_id}")
async def delete_eval_task(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    """删除对比评估任务及级联的样本、输出、裁判、人工评审、汇总（依赖库表 ON DELETE CASCADE）。"""
    r = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "评估任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(404, "评估任务不存在")
    await db.execute(delete(EvalTask).where(EvalTask.id == task_id))
    await db.flush()
    return {"ok": True, "id": task_id}


@router.post("/tasks")
async def create_task(
    body: TaskCreateBody,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    tid = str(uuid.uuid4())
    if len(body.model_names) < 2:
        raise HTTPException(400, "至少需要两个模型名用于对比")
    if (
        body.baseline_model_id is not None
        and body.finetuned_model_id is not None
        and body.baseline_model_id == body.finetuned_model_id
    ):
        raise HTTPException(400, "基线与待评估模型不能选择同一条微调模型记录")

    ingest_dump: dict[str, Any] = {}
    run_mock = True
    dataset: Dataset | None = None

    if body.dataset_id is not None:
        dataset = await _assert_dataset_readable(db, body.dataset_id, current)
        if body.baseline_model_id is not None:
            await _assert_model_readable(db, body.baseline_model_id, current)
        await _assert_model_readable(db, body.finetuned_model_id, current)
        ic = body.ingest or IngestConfigBody()
        ingest_full = ic.model_dump()
        run_mock = bool(ingest_full.get("run_mock_inference", True))
        ingest_dump = ingest_full

    rr_label = (body.remote_reference_label or "").strip()
    rlc_id = body.remote_llm_config_id
    if rlc_id is not None:
        cr = await db.execute(select(RemoteLlmConfig).where(RemoteLlmConfig.id == rlc_id))
        rcfg = cr.scalar_one_or_none()
        if not rcfg:
            raise HTTPException(404, "远程模型配置不存在")
        if not rr_label:
            rr_label = (rcfg.name or "").strip()
    if not rr_label:
        rr_label = "远程大模型 (Mock)"
    rr_cfg = body.remote_reference_config if isinstance(body.remote_reference_config, dict) else {}

    t = EvalTask(
        id=tid,
        name=body.name.strip(),
        description=body.description or "",
        created_at=datetime.utcnow(),
        model_names_json=json.dumps(body.model_names, ensure_ascii=False),
        dataset_id=dataset.id if dataset else None,
        baseline_model_id=body.baseline_model_id,
        finetuned_model_id=body.finetuned_model_id,
        remote_llm_config_id=rlc_id,
        remote_reference_label=rr_label[:255],
        remote_reference_config_json=json.dumps(rr_cfg, ensure_ascii=False),
        created_by=current.id,
        ingest_config_json=json.dumps(ingest_dump, ensure_ascii=False) if ingest_dump else "{}",
        status=TASK_STATUS_INGESTING if dataset is not None else TASK_STATUS_READY,
        status_message=None,
    )
    db.add(t)
    await db.flush()

    if dataset is None:
        await recompute_summary(db, tid)

    # 必须先提交任务行：后台任务在独立会话中跑，若此处未 commit，eval_tasks 对外不可见，
    # 会导致 eval_samples 外键失败或状态永远无法从 ingesting 更新。
    await db.commit()

    ingest_result: dict[str, Any] | None = None
    if dataset is not None:
        background_tasks.add_task(
            run_comparative_eval_ingest_job,
            tid,
            dataset.file_path,
            dict(ingest_dump),
            run_mock,
            dataset.id,
        )

    cnt = await db.execute(select(func.count()).select_from(EvalSample).where(EvalSample.task_id == tid))
    n_samples = cnt.scalar() or 0
    rc = await db.execute(
        select(func.count(func.distinct(EvalHumanReview.sample_id))).where(
            EvalHumanReview.sample_id.in_(select(EvalSample.id).where(EvalSample.task_id == tid))
        )
    )
    n_reviewed = rc.scalar() or 0
    await db.refresh(t)
    row = await _enrich_task_row(db, t, n_samples=n_samples, n_reviewed=n_reviewed)
    out = {**row, "ingest_result": ingest_result}
    if dataset is not None:
        out["ingest_queued"] = True
    return out


@router.post("/tasks/{task_id}/ingest-from-dataset")
async def ingest_task_from_dataset(
    task_id: str,
    body: IngestFromDatasetBody,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    """对已有任务重新从指定数据集灌入样本（会清除该任务下原样本、输出、裁判与人工评审）。"""
    r = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "评估任务不存在")

    dataset = await _assert_dataset_readable(db, body.dataset_id, current)
    if body.baseline_model_id is not None:
        await _assert_model_readable(db, body.baseline_model_id, current)
    await _assert_model_readable(db, body.finetuned_model_id, current)

    if (
        body.baseline_model_id is not None
        and body.finetuned_model_id is not None
        and body.baseline_model_id == body.finetuned_model_id
    ):
        raise HTTPException(400, "基线与待评估模型不能选择同一条微调模型记录")

    ic = body.ingest or IngestConfigBody()
    ingest_full = ic.model_dump()
    run_mock = bool(ingest_full.get("run_mock_inference", True))

    t.dataset_id = body.dataset_id
    t.baseline_model_id = body.baseline_model_id
    t.finetuned_model_id = body.finetuned_model_id
    if body.remote_reference_label is not None:
        t.remote_reference_label = (body.remote_reference_label or "").strip()[:255] or t.remote_reference_label
    if body.remote_reference_config is not None:
        t.remote_reference_config_json = json.dumps(body.remote_reference_config, ensure_ascii=False)
    if body.remote_llm_config_id is not None:
        cr = await db.execute(select(RemoteLlmConfig).where(RemoteLlmConfig.id == body.remote_llm_config_id))
        if not cr.scalar_one_or_none():
            raise HTTPException(404, "远程模型配置不存在")
        t.remote_llm_config_id = body.remote_llm_config_id
    t.ingest_config_json = json.dumps(ingest_full, ensure_ascii=False)
    t.status = TASK_STATUS_INGESTING
    t.status_message = None
    t.runner_pid = os.getpid()
    await db.commit()

    try:
        ingest_result = await ingest_dataset_into_task(
            db,
            task_id=task_id,
            file_path=dataset.file_path,
            ingest=ingest_full,
            run_mock_inference=run_mock,
            dataset_id=dataset.id,
        )
    except Exception as e:
        await db.rollback()
        t.status = TASK_STATUS_FAILED
        t.status_message = str(e)[:2000]
        t.runner_pid = None
        await db.commit()
        raise HTTPException(400, str(e)[:500])

    await db.refresh(t)
    if ingest_result.get("stopped") or t.status != TASK_STATUS_INGESTING:
        t.runner_pid = None
        await db.commit()
    elif not ingest_result.get("ok"):
        t.status = TASK_STATUS_FAILED
        t.status_message = str(ingest_result.get("error") or "灌入失败")[:2000]
        t.runner_pid = None
        await db.commit()
        raise HTTPException(400, ingest_result.get("error") or "灌入失败")
    else:
        t.status = TASK_STATUS_READY
        t.status_message = None
        t.runner_pid = None
        mode = ingest_result.get("inference_mode")
        if mode:
            ingest_full["inference_mode"] = mode
            t.ingest_config_json = json.dumps(ingest_full, ensure_ascii=False)
        await db.commit()

    cnt = await db.execute(select(func.count()).select_from(EvalSample).where(EvalSample.task_id == task_id))
    n_samples = cnt.scalar() or 0
    rc = await db.execute(
        select(func.count(func.distinct(EvalHumanReview.sample_id))).where(
            EvalHumanReview.sample_id.in_(select(EvalSample.id).where(EvalSample.task_id == task_id))
        )
    )
    n_reviewed = rc.scalar() or 0
    await db.refresh(t)
    row = await _enrich_task_row(db, t, n_samples=n_samples, n_reviewed=n_reviewed)
    return {**row, "ingest_result": ingest_result}



@router.post("/tasks/{task_id}/stop")
async def stop_comparative_task(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    """停止灌入中的人工评估。已落盘的样本保留，供继续评审和出报告。"""
    r = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "评估任务不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(t, "created_by", None) != current.id:
        raise HTTPException(404, "评估任务不存在")
    if t.status != TASK_STATUS_INGESTING:
        raise HTTPException(400, "只能停止灌入中的任务")
    t.status = TASK_STATUS_FAILED
    t.status_message = "用户终止，已保留已落盘的样本"
    t.runner_pid = None
    await db.commit()
    await recompute_summary(db, task_id)
    await db.commit()
    return {"message": "评估已终止", "status": TASK_STATUS_FAILED}


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    await _ensure_demo_seeded(db)
    r = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "评估任务不存在")
    cnt = await db.execute(select(func.count()).select_from(EvalSample).where(EvalSample.task_id == task_id))
    n_samples = cnt.scalar() or 0
    rc = await db.execute(
        select(func.count(func.distinct(EvalHumanReview.sample_id))).where(
            EvalHumanReview.sample_id.in_(select(EvalSample.id).where(EvalSample.task_id == task_id))
        )
    )
    n_reviewed = rc.scalar() or 0
    return await _enrich_task_row(db, t, n_samples=n_samples, n_reviewed=n_reviewed)


@router.get("/tasks/{task_id}/samples")
async def list_samples(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    filter_: FilterLiteral = Query("all", alias="filter"),
):
    await _ensure_demo_seeded(db)
    r = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
    if not r.scalar_one_or_none():
        raise HTTPException(404, "评估任务不存在")

    q = select(EvalSample).where(EvalSample.task_id == task_id)
    clause = _sample_filter_clause(filter_)
    if clause is not None:
        q = q.where(clause)
    q = q.order_by(EvalSample.id)

    count_q = select(func.count()).select_from(EvalSample).where(EvalSample.task_id == task_id)
    if clause is not None:
        count_q = count_q.where(clause)
    total = (await db.execute(count_q)).scalar() or 0

    offset = (page - 1) * page_size
    q = q.offset(offset).limit(page_size)
    samples = list((await db.execute(q)).scalars().all())

    sample_ids = [s.id for s in samples]
    judge_main: dict[str, EvalJudgement] = {}
    judge_ft_gt: dict[str, EvalJudgement] = {}
    if sample_ids:
        jr = await db.execute(
            select(EvalJudgement).where(
                EvalJudgement.sample_id.in_(sample_ids),
                EvalJudgement.model_a == BASELINE,
                EvalJudgement.model_b == FINETUNED,
                _axis_is_main_pair(),
            )
        )
        for j in jr.scalars().all():
            judge_main[j.sample_id] = j
        jr2 = await db.execute(
            select(EvalJudgement).where(
                EvalJudgement.sample_id.in_(sample_ids),
                EvalJudgement.axis == AXIS_FINETUNED_REFERENCE,
                EvalJudgement.model_a == FINETUNED,
                EvalJudgement.model_b == REFERENCE,
            )
        )
        for j in jr2.scalars().all():
            judge_ft_gt[j.sample_id] = j

    human_by_sample: dict[str, list[EvalHumanReview]] = {}
    if sample_ids:
        hrr = await db.execute(
            select(EvalHumanReview).where(EvalHumanReview.sample_id.in_(sample_ids))
        )
        for hr in hrr.scalars().all():
            human_by_sample.setdefault(hr.sample_id, []).append(hr)

    def _main_label(j: EvalJudgement | None) -> str | None:
        if not j:
            return None
        if j.winner == "A":
            return "baseline"
        if j.winner == "B":
            return "finetuned"
        if j.winner == "tie":
            return "tie"
        return None

    def _ft_gt_label(j: EvalJudgement | None) -> str | None:
        """A=待评估微调胜，B=Ground Truth（参考答案）胜。"""
        if not j:
            return None
        if j.winner == "A":
            return "finetuned"
        if j.winner == "B":
            return "ground_truth"
        if j.winner == "tie":
            return "tie"
        return None

    items = []
    for s in samples:
        jm = judge_main.get(s.id)
        jfg = judge_ft_gt.get(s.id)
        hrs = human_by_sample.get(s.id, [])
        human_count = len(hrs)
        human_reviewed = human_count > 0
        human_high_error = any(
            (hr.score is not None and hr.score <= 2)
            or ((hr.error_type or "").lower() in ("hallucination", "safety"))
            for hr in hrs
        )
        inp = parse_json_field(s.input_json, {})
        meta = inp.get("_eval_meta") or {}
        main_l = _main_label(jm)
        ft_gt_l = _ft_gt_label(jfg)
        items.append(
            {
                "id": s.id,
                "category": meta.get("category"),
                "scene": meta.get("scene"),
                "modality": meta.get("modality"),
                # 主轴（基线 vs 微调），与详情中 axis=baseline_vs_finetuned 一致
                "llm_main_winner": jm.winner if jm else None,
                "llm_main_winner_label": main_l,
                # 待评估微调 vs GT，与详情中 axis=finetuned_vs_reference 一致
                "llm_finetuned_vs_gt_winner": jfg.winner if jfg else None,
                "llm_finetuned_vs_gt_label": ft_gt_l,
                "human_reviewed": human_reviewed,
                "human_review_count": human_count,
                "human_high_error": human_high_error,
                # 兼容旧前端字段
                "judge_winner": jm.winner if jm else None,
                "judge_winner_label": main_l,
            }
        )
    return {"total": total, "page": page, "page_size": page_size, "filter": filter_, "items": items}


@router.get("/tasks/{task_id}/samples/{sample_id}")
async def get_sample_detail(
    task_id: str,
    sample_id: str,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    await _ensure_demo_seeded(db)
    r = await db.execute(
        select(EvalSample)
        .options(
            selectinload(EvalSample.outputs).selectinload(EvalOutput.metrics),
            selectinload(EvalSample.judgements),
            selectinload(EvalSample.human_reviews),
        )
        .where(EvalSample.id == sample_id, EvalSample.task_id == task_id)
    )
    s = r.scalar_one_or_none()
    if not s:
        raise HTTPException(404, "样本不存在")

    tr = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
    ev_task = tr.scalar_one_or_none()
    dataset_id = ev_task.dataset_id if ev_task else None

    outputs_by_model: dict[str, dict] = {}
    for o in s.outputs:
        metrics = {m.metric_name: m.value for m in o.metrics}
        outputs_by_model[o.model_name] = {
            "output_id": o.id,
            "output": parse_json_field(o.output_json, {}),
            "latency": o.latency,
            "tokens": o.tokens,
            "metrics": metrics,
        }

    _axis_order = {
        AXIS_BASELINE_FINETUNED: 0,
        AXIS_FINETUNED_REFERENCE: 1,
        AXIS_BASELINE_REFERENCE: 2,
    }

    def _judgement_row(j: EvalJudgement) -> dict[str, Any]:
        ax = (j.axis or "").strip() or AXIS_BASELINE_FINETUNED
        return {
            "id": j.id,
            "model_a": j.model_a,
            "model_b": j.model_b,
            "winner": j.winner,
            "score_a": j.score_a,
            "score_b": j.score_b,
            "reason": j.reason,
            "axis": ax,
            "axis_label": JUDGE_AXIS_LABELS.get(ax, ax),
        }

    judgements = sorted(
        (_judgement_row(j) for j in s.judgements),
        key=lambda row: _axis_order.get(row["axis"], 9),
    )
    reviews = [
        {
            "id": hr.id,
            "reviewer": hr.reviewer,
            "preferred_model": hr.preferred_model,
            "score": hr.score,
            "error_type": hr.error_type,
            "comment": hr.comment,
            "created_at": _iso(hr.created_at),
        }
        for hr in s.human_reviews
    ]

    return {
        "id": s.id,
        "task_id": task_id,
        "dataset_id": dataset_id,
        "input": parse_json_field(s.input_json, {}),
        "ground_truth": parse_json_field(s.ground_truth_json, {}),
        "outputs_by_model": outputs_by_model,
        "judgements": judgements,
        "human_reviews": reviews,
    }


@router.post("/tasks/{task_id}/samples/{sample_id}/human-review")
async def submit_human_review(
    task_id: str,
    sample_id: str,
    body: HumanReviewBody,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:eval_review")),
):
    r = await db.execute(
        select(EvalSample).where(EvalSample.id == sample_id, EvalSample.task_id == task_id)
    )
    if not r.scalar_one_or_none():
        raise HTTPException(404, "样本不存在")

    if body.preferred_model not in (BASELINE, FINETUNED, "tie"):
        raise HTTPException(400, "preferred_model 必须为 baseline、finetuned 或 tie")

    reviewer = getattr(current, "username", None) or str(current.id)
    hr = EvalHumanReview(
        id=str(uuid.uuid4()),
        sample_id=sample_id,
        reviewer=reviewer,
        preferred_model=body.preferred_model,
        score=body.score,
        error_type=body.error_type or None,
        comment=body.comment or "",
        created_at=datetime.utcnow(),
    )
    db.add(hr)
    await db.flush()
    await recompute_summary(db, task_id)
    return {"id": hr.id, "ok": True}


@router.post("/tasks/{task_id}/mock-llm-judge")
async def mock_llm_judge(
    task_id: str,
    body: MockJudgeBody | None = None,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    """占位：接入 GPT-4o / Claude Vision 时替换为真实调用；当前按规则生成 pairwise 结果。"""
    r = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
    if not r.scalar_one_or_none():
        raise HTTPException(404, "评估任务不存在")

    body = body or MockJudgeBody()
    q = select(EvalSample.id).where(EvalSample.task_id == task_id)
    if body.sample_ids:
        q = q.where(EvalSample.id.in_(body.sample_ids))
    ids = [x[0] for x in (await db.execute(q)).all()]
    if not ids:
        return {"updated": 0, "message": "无样本"}

    if body.replace_existing:
        await db.execute(delete(EvalJudgement).where(EvalJudgement.sample_id.in_(ids)))

    updated = 0
    for sid in ids:
        sr = await db.execute(select(EvalSample).where(EvalSample.id == sid))
        sample = sr.scalar_one_or_none()
        if not sample:
            continue
        gt = parse_json_field(sample.ground_truth_json, {})
        out_r = await db.execute(
            select(EvalOutput).where(EvalOutput.sample_id == sid, EvalOutput.model_name.in_([BASELINE, FINETUNED]))
        )
        outs = {o.model_name: o for o in out_r.scalars().all()}
        if BASELINE not in outs or FINETUNED not in outs:
            continue
        mb = await db.execute(select(EvalMetric).where(EvalMetric.output_id == outs[BASELINE].id))
        mf = await db.execute(select(EvalMetric).where(EvalMetric.output_id == outs[FINETUNED].id))
        metrics_b = {m.metric_name: m.value for m in mb.scalars().all()}
        metrics_f = {m.metric_name: m.value for m in mf.scalars().all()}
        oj_b = parse_json_field(outs[BASELINE].output_json, {})
        oj_f = parse_json_field(outs[FINETUNED].output_json, {})
        pb, pf = str(oj_b.get("text", "")), str(oj_f.get("text", ""))
        for j in build_mock_three_judgements(sid, gt, pb, pf, metrics_b, metrics_f):
            db.add(j)
        updated += 1

    await db.flush()
    await recompute_summary(db, task_id)
    return {"updated": updated}


@router.post("/tasks/{task_id}/refresh-summary")
async def refresh_summary(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    r = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
    if not r.scalar_one_or_none():
        raise HTTPException(404, "评估任务不存在")
    await recompute_summary(db, task_id)
    return {"ok": True}


@router.get("/tasks/{task_id}/report")
async def get_report(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
    download: bool = Query(False, description="Content-Disposition: attachment"),
):
    await _ensure_demo_seeded(db)
    r = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "评估任务不存在")

    sr = await db.execute(select(EvalSummary).where(EvalSummary.task_id == task_id))
    summaries = {s.model_name: s for s in sr.scalars().all()}

    jrows = await db.execute(
        select(EvalJudgement).where(
            EvalJudgement.sample_id.in_(select(EvalSample.id).where(EvalSample.task_id == task_id)),
            EvalJudgement.model_a == BASELINE,
            EvalJudgement.model_b == FINETUNED,
            _axis_is_main_pair(),
        )
    )
    judges = list(jrows.scalars().all())
    ft_wins = sum(1 for j in judges if j.winner == "B")
    ft_win_rate = ft_wins / len(judges) if judges else 0.0

    hrows = await db.execute(
        select(EvalHumanReview).where(
            EvalHumanReview.sample_id.in_(select(EvalSample.id).where(EvalSample.task_id == task_id))
        )
    )
    reviews = list(hrows.scalars().all())
    avg_score, hallucination_rate, reviewed_sample_count, _ = aggregate_human_review_metrics_sample_equal(
        reviews
    )
    hr_display = hallucination_rate if hallucination_rate is not None else 0.0

    srows = await db.execute(select(EvalSample).where(EvalSample.task_id == task_id))
    samples = list(srows.scalars().all())

    by_category: dict[str, dict[str, Any]] = {}
    for s in samples:
        inp = parse_json_field(s.input_json, {})
        meta = inp.get("_eval_meta") or {}
        cat = meta.get("category") or "unknown"
        by_category.setdefault(cat, {"count": 0, "finetuned_wins": 0, "judge_total": 0})
        by_category[cat]["count"] += 1

    for j in judges:
        s = next((x for x in samples if x.id == j.sample_id), None)
        if not s:
            continue
        inp = parse_json_field(s.input_json, {})
        meta = inp.get("_eval_meta") or {}
        cat = meta.get("category") or "unknown"
        by_category.setdefault(cat, {"count": 0, "finetuned_wins": 0, "judge_total": 0})
        by_category[cat]["judge_total"] += 1
        if j.winner == "B":
            by_category[cat]["finetuned_wins"] += 1

    for cat, v in by_category.items():
        n = v["judge_total"] or 0
        v["finetuned_win_rate"] = round(v["finetuned_wins"] / n, 4) if n else None

    finetuned_lost_ids = [j.sample_id for j in judges if j.winner == "A"]
    high_error_ids = []
    hr_by_sample: dict[str, list[EvalHumanReview]] = {}
    for hr in reviews:
        hr_by_sample.setdefault(hr.sample_id, []).append(hr)
    for sid, lst in hr_by_sample.items():
        for hr in lst:
            if hr.score is not None and hr.score <= 2:
                high_error_ids.append(sid)
                break
            if (hr.error_type or "").lower() in ("hallucination", "safety"):
                high_error_ids.append(sid)
                break

    core = {
        "finetuned_win_rate": round(ft_win_rate, 4),
        "avg_score": round(avg_score, 4) if avg_score is not None else None,
        "hallucination_rate": round(hr_display, 4),
        "judge_pair": f"{BASELINE} vs {FINETUNED}",
        "judge_axis_note": "微调胜率仅统计「基线 vs 微调」裁判轴；另含微调↔GT、基线↔GT 轴见单条样本。",
        "human_review_axis_note": "人工均分与幻觉率为样本等权：同一样本多人评审时先在样本内对分数取平均，再跨样本平均；幻觉率为「有人审的样本」中带幻觉标注的样本占比。",
        "sample_count": len(samples),
        "judge_count": len(judges),
        "human_review_count": len(reviews),
        "human_reviewed_sample_count": reviewed_sample_count,
    }

    rep_bf = await _task_baseline_fields(db, t)
    payload = {
        "task": {
            "id": t.id,
            "name": t.name,
            "description": t.description,
            "created_at": _iso(t.created_at),
            "model_names": _task_model_names(t),
            "dataset_id": t.dataset_id,
            "baseline_model_id": t.baseline_model_id,
            "baseline_is_remote_llm": rep_bf["baseline_is_remote_llm"],
            "baseline_display_name": rep_bf["baseline_display_name"],
            "remote_reference_label": rep_bf["remote_reference_label"],
            "remote_llm_config_id": rep_bf["remote_llm_config_id"],
            "remote_llm_config_name": rep_bf["remote_llm_config_name"],
            "remote_llm_model": rep_bf["remote_llm_model"],
            "remote_reference_config": parse_json_field(getattr(t, "remote_reference_config_json", None) or "{}", {}),
            "finetuned_model_id": t.finetuned_model_id,
            "ingest_config": parse_json_field(t.ingest_config_json, {}),
        },
        "core_metrics": core,
        "summary_rows": [
            {
                "model_name": name,
                "avg_score": summaries[name].avg_score if name in summaries else None,
                "win_rate": summaries[name].win_rate if name in summaries else None,
                "hallucination_rate": summaries[name].hallucination_rate if name in summaries else None,
            }
            for name in _task_model_names(t)
        ],
        "distribution_by_category": by_category,
        "bad_cases": {
            "finetuned_lost_sample_ids": finetuned_lost_ids,
            "high_error_sample_ids": list(dict.fromkeys(high_error_ids)),
        },
        "generated_at": _iso(datetime.utcnow()),
    }

    if download:
        return JSONResponse(
            content=payload,
            headers={"Content-Disposition": f'attachment; filename="comparative-eval-{task_id}.json"'},
        )
    return payload


def _remote_config_dict(c: RemoteLlmConfig, *, include_secret: bool) -> dict[str, Any]:
    extra = parse_json_field(c.extra_headers_json, {})
    if not isinstance(extra, dict):
        extra = {}
    return {
        "id": c.id,
        "name": c.name,
        "base_url": c.base_url,
        "model": c.model,
        "extra_headers": extra,
        "has_api_key": bool((c.api_key or "").strip()),
        "api_key": c.api_key if include_secret else ("" if not (c.api_key or "").strip() else "********"),
        "created_at": _iso(c.created_at),
        "created_by": c.created_by,
    }


@router.get("/remote-llm-configs")
async def list_remote_llm_configs(
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    r = await db.execute(select(RemoteLlmConfig).order_by(RemoteLlmConfig.created_at.desc()))
    rows = list(r.scalars().all())
    return {"items": [_remote_config_dict(c, include_secret=False) for c in rows]}


@router.post("/remote-llm-configs")
async def create_remote_llm_config(
    body: RemoteLlmConfigCreateBody,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    name = body.name.strip()
    er = await db.execute(select(RemoteLlmConfig.id).where(RemoteLlmConfig.name == name))
    if er.scalar_one_or_none():
        raise HTTPException(400, "配置名称已存在")
    c = RemoteLlmConfig(
        name=name,
        base_url=(body.base_url or "").strip() or "https://api.openai.com/v1",
        api_key=body.api_key or "",
        model=(body.model or "").strip() or "gpt-4o-mini",
        extra_headers_json=json.dumps(body.extra_headers or {}, ensure_ascii=False),
        created_by=current.id,
    )
    db.add(c)
    await db.flush()
    await db.refresh(c)
    return _remote_config_dict(c, include_secret=True)


@router.put("/remote-llm-configs/{config_id}")
async def update_remote_llm_config(
    config_id: int,
    body: RemoteLlmConfigUpdateBody,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    r = await db.execute(select(RemoteLlmConfig).where(RemoteLlmConfig.id == config_id))
    c = r.scalar_one_or_none()
    if not c:
        raise HTTPException(404, "配置不存在")
    if body.name is not None:
        nn = body.name.strip()
        if nn and nn != c.name:
            er = await db.execute(select(RemoteLlmConfig.id).where(RemoteLlmConfig.name == nn))
            if er.scalar_one_or_none():
                raise HTTPException(400, "配置名称已存在")
            c.name = nn
    if body.base_url is not None:
        c.base_url = body.base_url.strip() or c.base_url
    if body.model is not None:
        c.model = body.model.strip() or c.model
    if body.api_key is not None:
        c.api_key = body.api_key
    if body.extra_headers is not None:
        c.extra_headers_json = json.dumps(body.extra_headers, ensure_ascii=False)
    await db.flush()
    await db.refresh(c)
    return _remote_config_dict(c, include_secret=True)


@router.delete("/remote-llm-configs/{config_id}")
async def delete_remote_llm_config(
    config_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    r = await db.execute(select(RemoteLlmConfig).where(RemoteLlmConfig.id == config_id))
    c = r.scalar_one_or_none()
    if not c:
        raise HTTPException(404, "配置不存在")
    await db.delete(c)
    return {"ok": True}


@router.post("/remote-llm-configs/{config_id}/test")
async def test_remote_llm_config(
    config_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:comparative_eval")),
):
    r = await db.execute(select(RemoteLlmConfig).where(RemoteLlmConfig.id == config_id))
    c = r.scalar_one_or_none()
    if not c:
        raise HTTPException(404, "配置不存在")
    base = (c.base_url or "").strip().rstrip("/")
    if not base:
        raise HTTPException(400, "base_url 为空")
    url = f"{base}/chat/completions"
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if (c.api_key or "").strip():
        headers["Authorization"] = f"Bearer {c.api_key.strip()}"
    extra = parse_json_field(c.extra_headers_json, {})
    if isinstance(extra, dict):
        for k, v in extra.items():
            if isinstance(k, str) and isinstance(v, str):
                headers[k] = v
    payload = {
        "model": (c.model or "").strip() or "gpt-4o-mini",
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 8,
    }
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
        ok = resp.status_code < 400
        snippet = (resp.text or "")[:800]
        return {
            "ok": ok,
            "status_code": resp.status_code,
            "message": "连通正常" if ok else "接口返回非成功状态",
            "body_snippet": snippet,
        }
    except httpx.RequestError as e:
        return {"ok": False, "status_code": None, "message": str(e), "body_snippet": ""}
