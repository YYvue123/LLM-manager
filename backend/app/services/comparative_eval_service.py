"""多模型对比评估：演示数据种子、报告聚合（可替换为真实推理 / Judge API）"""
from __future__ import annotations

import json
import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.comparative_eval import (
    EvalTask,
    EvalSample,
    EvalOutput,
    EvalMetric,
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
DEMO_TASK_ID = "demo-comparative-001"
# 浏览器可直接播放的短演示资源（演示任务无 dataset_id 时使用绝对 URL）
# H.264 MP4：比部分环境下的 WebM 更易被 <video> 解码播放（MDN CC0 示例）
DEMO_PUBLIC_VIDEO = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"
DEMO_PUBLIC_AUDIO_MP3 = "https://interactive-examples.mdn.mozilla.net/media/cc0-audio/t-rex-roar.mp3"
DEMO_PUBLIC_IMAGE = "https://picsum.photos/seed/ce-demo/320/200"


def _j(metric: str, val: float) -> dict:
    return {"id": str(uuid.uuid4()), "metric_name": metric, "value": val}


def _out(
    sid: str,
    model: str,
    text: str,
    latency: float,
    tokens: int,
    metrics: list[dict],
    *,
    image: str | None = None,
    audio: str | None = None,
    video: str | None = None,
) -> tuple[dict, list[dict]]:
    oid = str(uuid.uuid4())
    payload: dict[str, Any] = {"text": text, "image": image, "audio": audio, "video": video}
    out = {
        "id": oid,
        "sample_id": sid,
        "model_name": model,
        "output_json": json.dumps(payload, ensure_ascii=False),
        "latency": latency,
        "tokens": tokens,
    }
    ms = []
    for m in metrics:
        ms.append({"id": m["id"], "output_id": oid, "metric_name": m["metric_name"], "value": m["value"]})
    return out, ms


async def seed_demo_comparative_eval_if_empty(db: AsyncSession) -> bool:
    """若无对比评估任务则写入一套可演示的 Mock 数据。返回是否执行了写入。"""
    r = await db.execute(select(EvalTask).limit(1))
    if r.scalar_one_or_none():
        return False

    model_names = [BASELINE, FINETUNED]
    task = EvalTask(
        id=DEMO_TASK_ID,
        name="手册问答：远程大模型 vs 微调（演示）",
        description="Mock：左侧 baseline 模拟远程强模型输出，右侧 finetuned 为微调侧；可绑定真实 API 与平台微调模型记录。",
        created_at=datetime.utcnow(),
        model_names_json=json.dumps(model_names, ensure_ascii=False),
        baseline_model_id=None,
        remote_reference_label="GPT-4o (Mock)",
        remote_reference_config_json="{}",
        status="ready",
        status_message=None,
    )
    db.add(task)

    rows: list[dict[str, Any]] = [
        {
            "input": {
                "text": "简述 A320 液压系统出现低压告警时，机组应执行的初步检查顺序。",
                "image": None,
                "_eval_meta": {"category": "manual_qa", "scene": "maintenance", "modality": "text"},
            },
            "gt": {"text": "先确认告警真实性，检查液压油量与泵开关，再按 QRH 执行相应程序。"},
            "b_out": "出现低压时，应先核实是否为传感器误报，然后检查液压油箱油面与电动泵状态，再查阅快速检查单。",
            "f_out": "低压告警时按手册：确认指示→检查油量与泵→执行 QRH「液压低压」程序；避免在未确认前复位。",
            "judge": ("B", 6.5, 8.2, "微调版更贴近 QRH 步骤与安全边界。"),
            "human": ("finetuned", 5, None, "更完整。"),
            "m_b": [("bleu", 0.18), ("rouge_l", 0.22), ("latency_ms", 420), ("token_cost", 0.0012)],
            "m_f": [("bleu", 0.31), ("rouge_l", 0.38), ("latency_ms", 480), ("token_cost", 0.0014)],
        },
        {
            "input": {
                "text": "根据图片描述：图中红色指示灯亮起代表什么？",
                "image": DEMO_PUBLIC_IMAGE,
                "audio": DEMO_PUBLIC_AUDIO_MP3,
                "_eval_meta": {"category": "multimodal", "scene": "cockpit", "modality": "image_text"},
            },
            "gt": {
                "text": "主注意灯（MASTER CAUTION）亮起，需查看 EICAS 具体信息。",
                "image": DEMO_PUBLIC_IMAGE,
            },
            "b_out": "可能是发动机火警，建议立即关车。",
            "f_out": "该灯通常为主注意，应结合 EICAS 消息判断具体系统，而非直接推断火警。",
            "b_media": {"image": DEMO_PUBLIC_IMAGE},
            "f_media": {"image": DEMO_PUBLIC_IMAGE, "audio": DEMO_PUBLIC_AUDIO_MP3},
            "judge": ("B", 4.0, 8.8, "基线幻觉严重；微调版正确指向 EICAS。"),
            "m_b": [("clip_similarity", 0.41), ("mm_judge_score", 3.1)],
            "m_f": [("clip_similarity", 0.62), ("mm_judge_score", 8.4)],
        },
        {
            "input": {
                "text": "电报解析：QU ZGGG 1200 中 1200 可能表示什么？",
                "image": None,
                "_eval_meta": {"category": "telegraph", "scene": "dispatch", "modality": "text"},
            },
            "gt": {"text": "需结合报文类型与字段位置判断，常见为时间或高度层简写，应查规范。"},
            "b_out": "1200 是海拔高度 1200 英尺。",
            "f_out": "在 QU 报文中 1200 更常与时序或计划字段相关，需对照电报模板确认，不宜单一解读为高度。",
            "judge": ("B", 5.2, 7.9, "基线过度确定；微调表述更谨慎。"),
            "human": ("finetuned", 4, "incomplete", "基线太短。"),
            "m_b": [("accuracy", 0.0), ("bleu", 0.12)],
            "m_f": [("accuracy", 0.5), ("bleu", 0.24)],
        },
        {
            "input": {
                "text": "生成一段给排故员的简短工单摘要（输入故障：左发滑油压力波动）。",
                "image": None,
                "_eval_meta": {"category": "generation", "scene": "maintenance", "modality": "text"},
            },
            "gt": {"text": "左发滑油压力波动，需按 MEL/手册检查传感器与滑油系统。"},
            "b_out": "左发滑油压力波动，建议更换右发燃油泵。",
            "f_out": "左发滑油压力波动：优先检查滑油滤、传感器与相关线路，按手册执行泄漏与压力测试。",
            "judge": ("B", 3.5, 8.6, "基线出现跨系统错误建议。"),
            "human": ("finetuned", 5, "hallucination", "基线胡编部件。"),
            "m_b": [("helpfulness", 2.1), ("correctness", 2.0)],
            "m_f": [("helpfulness", 8.7), ("correctness", 8.5)],
        },
        {
            "input": {
                "text": "对比说明：微调模型在指令遵循上应关注哪些指标？",
                "image": None,
                "_eval_meta": {"category": "instruction", "scene": "lab", "modality": "text"},
            },
            "gt": {"text": "IFEval、格式遵循率、工具调用成功率等。"},
            "b_out": "主要看 BLEU。",
            "f_out": "除 BLEU/ROUGE 外，应关注指令遵循基准（如 IFEval）、结构化输出与工具调用成功率，并结合人工 A/B。",
            "judge": ("B", 5.0, 8.0, "微调覆盖更全面。"),
            "m_b": [("completeness", 3.0)],
            "m_f": [("completeness", 8.2)],
        },
        {
            "input": {
                "text": "（演示视频）描述上一段检查视频中的违规点。",
                "image": None,
                "video": DEMO_PUBLIC_VIDEO,
                "_eval_meta": {"category": "video", "scene": "safety", "modality": "text_video"},
            },
            "gt": {
                "text": "未佩戴防护手套接触旋转部件（示例）。",
                "video": DEMO_PUBLIC_VIDEO,
            },
            "b_out": "未发现违规。",
            "f_out": "视频中可见动作细节，操作人员未戴手套靠近旋转区域，属于潜在违规，建议复核 SOP。",
            "b_media": {"video": DEMO_PUBLIC_VIDEO},
            "f_media": {"video": DEMO_PUBLIC_VIDEO},
            "judge": ("B", 4.2, 7.8, "基线漏检；微调更细。"),
            "m_b": [("video_placeholder_score", 2.0)],
            "m_f": [("video_placeholder_score", 6.5)],
        },
        {
            "input": {
                "text": "将下列检查项转为 JSON 列表：燃油、液压、电气。",
                "image": None,
                "_eval_meta": {"category": "format", "scene": "maintenance", "modality": "text"},
            },
            "gt": {"text": '["燃油","液压","电气"]'},
            "b_out": "燃油、液压、电气",
            "f_out": '["燃油","液压","电气"]',
            "judge": ("B", 6.0, 9.0, "微调满足格式。"),
            "m_b": [("exact_match", 0.0)],
            "m_f": [("exact_match", 1.0)],
        },
        {
            "input": {
                "text": "乘客询问：为什么延误？请生成礼貌答复模板。",
                "image": None,
                "_eval_meta": {"category": "customer", "scene": "dispatch", "modality": "text"},
            },
            "gt": {"text": "因运行调整/天气/流量控制等原因，致歉并说明预计更新渠道。"},
            "b_out": "我们从不延误。",
            "f_out": "抱歉让您久等，本次延误可能由天气或流量控制引起，我们会通过广播与登机口屏更新预计起飞时间。",
            "judge": ("tie", 7.0, 7.2, "礼貌程度接近，微调信息更完整。"),
            "human": ("tie", 4, "off_topic", "基线不专业。"),
            "m_b": [("safety", 2.0)],
            "m_f": [("safety", 8.0)],
        },
    ]

    for i, row in enumerate(rows):
        sid = f"{DEMO_TASK_ID}-s{i+1:02d}"
        samp = EvalSample(
            id=sid,
            task_id=DEMO_TASK_ID,
            input_json=json.dumps(row["input"], ensure_ascii=False),
            ground_truth_json=json.dumps(row["gt"], ensure_ascii=False),
        )
        db.add(samp)

        metrics_b = [_j(m, v) for m, v in row["m_b"]]
        metrics_f = [_j(m, v) for m, v in row["m_f"]]
        bm = row.get("b_media") or {}
        fm = row.get("f_media") or {}
        ob, mb = _out(
            sid,
            BASELINE,
            row["b_out"],
            0.35 + i * 0.02,
            120 + i * 5,
            metrics_b,
            image=bm.get("image"),
            audio=bm.get("audio"),
            video=bm.get("video"),
        )
        of_, mf = _out(
            sid,
            FINETUNED,
            row["f_out"],
            0.42 + i * 0.02,
            130 + i * 6,
            metrics_f,
            image=fm.get("image"),
            audio=fm.get("audio"),
            video=fm.get("video"),
        )
        db.add(EvalOutput(**ob))
        db.add(EvalOutput(**of_))
        for m in mb + mf:
            db.add(EvalMetric(**m))

        w, sa, sb, reason = row["judge"]
        db.add(
            EvalJudgement(
                id=str(uuid.uuid4()),
                sample_id=sid,
                model_a=BASELINE,
                model_b=FINETUNED,
                winner=w,
                score_a=sa,
                score_b=sb,
                reason=reason,
                axis=AXIS_BASELINE_FINETUNED,
            )
        )
        gt = row["gt"]
        ref_t = str(gt.get("text") or "")
        sim_b = len(set(row["b_out"]) & set(ref_t)) / max(len(set(ref_t)), 1) if ref_t else 0.4
        sim_f = len(set(row["f_out"]) & set(ref_t)) / max(len(set(ref_t)), 1) if ref_t else 0.5
        wb, sba, sbb, rb = (
            ("A", 8.0, 5.5, "[Mock] 微调输出更接近参考答案。")
            if sim_f > sim_b + 0.05
            else ("B", 5.5, 8.0, "[Mock] 参考答案与微调差异更大。")
            if sim_b > sim_f + 0.05
            else ("tie", 7.0, 7.0, "[Mock] 与参考答案接近度相当。")
        )
        db.add(
            EvalJudgement(
                id=str(uuid.uuid4()),
                sample_id=sid,
                model_a=FINETUNED,
                model_b=REFERENCE,
                winner=wb,
                score_a=sba,
                score_b=sbb,
                reason=rb,
                axis=AXIS_FINETUNED_REFERENCE,
            )
        )
        wc, sca, scb, rc = (
            ("A", 7.5, 6.0, "[Mock] 远程基线输出更接近参考答案。")
            if sim_b > sim_f
            else ("B", 5.8, 8.0, "[Mock] 参考答案相对基线更可信。")
            if sim_f > sim_b
            else ("tie", 7.0, 7.1, "[Mock] 基线与参考答案对齐度接近。")
        )
        db.add(
            EvalJudgement(
                id=str(uuid.uuid4()),
                sample_id=sid,
                model_a=BASELINE,
                model_b=REFERENCE,
                winner=wc,
                score_a=sca,
                score_b=scb,
                reason=rc,
                axis=AXIS_BASELINE_REFERENCE,
            )
        )

        if "human" in row:
            pref, sc, et, com = row["human"]
            db.add(
                EvalHumanReview(
                    id=str(uuid.uuid4()),
                    sample_id=sid,
                    reviewer="demo_reviewer",
                    preferred_model=pref,
                    score=sc,
                    error_type=et,
                    comment=com or "",
                    created_at=datetime.utcnow(),
                )
            )

    await db.flush()
    await recompute_summary(db, DEMO_TASK_ID)
    return True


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
