"""多模型对比评估：报告聚合（可替换为真实推理 / Judge API）"""
from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.comparative_eval import (
    EvalTask,
    EvalSample,
    EvalJudgement,
    EvalHumanReview,
    EvalSummary,
)

BASELINE = "baseline"
FINETUNED = "finetuned"
REFERENCE = "reference"
AXIS_BASELINE_FINETUNED = "baseline_vs_finetuned"
AXIS_FINETUNED_REFERENCE = "finetuned_vs_reference"
AXIS_BASELINE_REFERENCE = "baseline_vs_reference"


def aggregate_human_review_metrics_sample_equal(
    reviews: list[EvalHumanReview],
) -> tuple[float | None, float | None, int, int]:
    """
    人工评审按「样本等权」聚合（用于报告与 eval_summary）：
    - avg_score：每个 sample_id 内对非空 score 求算术平均，再对所有「至少有一条分数」的样本求算术平均。
    - hallucination_rate：分母为「至少有一条人工评审」的样本数；分子为其中「至少一条 error_type 为 hallucination」的样本数。
    返回 (avg_score, hallucination_rate, reviewed_sample_count, review_row_count)；无评审记录时前两项为 None。
    """
    if not reviews:
        return None, None, 0, 0

    by_sample: dict[str, list[EvalHumanReview]] = defaultdict(list)
    for r in reviews:
        by_sample[r.sample_id].append(r)

    per_sample_score_means: list[float] = []
    halluc_samples = 0
    for lst in by_sample.values():
        scores = [x.score for x in lst if x.score is not None]
        if scores:
            per_sample_score_means.append(sum(scores) / len(scores))
        if any((x.error_type or "").lower() == "hallucination" for x in lst):
            halluc_samples += 1

    n_samples = len(by_sample)
    avg_score = (
        sum(per_sample_score_means) / len(per_sample_score_means)
        if per_sample_score_means
        else None
    )
    hallucination_rate = halluc_samples / n_samples if n_samples else None
    return avg_score, hallucination_rate, n_samples, len(reviews)


async def recompute_summary(db: AsyncSession, task_id: str) -> None:
    """根据 judgements / human_reviews 重写 eval_summary 行。"""
    r = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
    task = r.scalar_one_or_none()
    if not task:
        return

    jrows = await db.execute(
        select(EvalJudgement).where(
            EvalJudgement.sample_id.in_(
                select(EvalSample.id).where(EvalSample.task_id == task_id)
            )
        )
    )
    judges = list(jrows.scalars().all())

    baseline_wins = finetuned_wins = ties = 0
    for j in judges:
        ax = (getattr(j, "axis", None) or "").strip() or AXIS_BASELINE_FINETUNED
        if ax != AXIS_BASELINE_FINETUNED:
            continue
        if j.model_a == BASELINE and j.model_b == FINETUNED:
            if j.winner == "A":
                baseline_wins += 1
            elif j.winner == "B":
                finetuned_wins += 1
            else:
                ties += 1

    total_pair = baseline_wins + finetuned_wins + ties
    br = baseline_wins / total_pair if total_pair else None
    fr = finetuned_wins / total_pair if total_pair else None

    hrows = await db.execute(
        select(EvalHumanReview).where(
            EvalHumanReview.sample_id.in_(
                select(EvalSample.id).where(EvalSample.task_id == task_id)
            )
        )
    )
    reviews = list(hrows.scalars().all())
    avg_score, halluc_rate, _, _ = aggregate_human_review_metrics_sample_equal(reviews)

    await db.execute(delete(EvalSummary).where(EvalSummary.task_id == task_id))
    db.add(
        EvalSummary(
            task_id=task_id,
            model_name=BASELINE,
            avg_score=avg_score,
            win_rate=br,
            hallucination_rate=halluc_rate,
        )
    )
    db.add(
        EvalSummary(
            task_id=task_id,
            model_name=FINETUNED,
            avg_score=avg_score,
            win_rate=fr,
            hallucination_rate=halluc_rate,
        )
    )


def parse_json_field(raw: str | None, default: Any = None) -> Any:
    if default is None:
        default = {}
    if not raw:
        return default
    try:
        return json.loads(raw) if isinstance(raw, str) else default
    except Exception:
        return default
