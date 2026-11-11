"""从平台「数据集」灌入对比评估样本，并对 baseline/finetuned 生成 Mock 双路输出（多模态 + 三路裁判轴）。"""
from __future__ import annotations

import json
import os
import random
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.comparative_eval import EvalTask, EvalSample, EvalOutput, EvalMetric, EvalJudgement, EvalHumanReview
from app.services.comparative_eval_service import (
    BASELINE,
    FINETUNED,
    REFERENCE,
    AXIS_BASELINE_FINETUNED,
    AXIS_FINETUNED_REFERENCE,
    AXIS_BASELINE_REFERENCE,
    recompute_summary,
)
from app.services.evaluation_runner import _get_prompt_and_target, compute_metrics


def read_dataset_samples(file_path: str, max_samples: int) -> list[dict]:
    max_samples = max(1, min(int(max_samples or 100), 500))
    rows: list[dict] = []
    if not file_path or not os.path.isfile(file_path):
        return rows
    ext = Path(file_path).suffix.lower()
    if ext == ".zip":
        try:
            from app.services.tinyllava_data import inspect_zip
            from app.services.evaluation_runner import _pairs_from_record

            for sample in inspect_zip(Path(file_path)):
                for row in _pairs_from_record(sample):
                    rows.append(row)
                    if len(rows) >= max_samples:
                        return rows
        except Exception:
            return []
        return rows
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            if ext == ".jsonl":
                for line in f:
                    if len(rows) >= max_samples:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
            elif ext == ".json":
                data = json.load(f)
                arr = data if isinstance(data, list) else [data]
                rows = arr[:max_samples]
            elif ext == ".csv":
                import csv

                reader = csv.DictReader(f)
                for i, row in enumerate(reader):
                    if i >= max_samples:
                        break
                    rows.append(dict(row))
            else:
                for line in f:
                    if len(rows) >= max_samples:
                        break
                    line = line.strip()
                    if line:
                        rows.append({"instruction": line[:2000], "output": ""})
    except Exception:
        return []
    return rows


def _media_url(dataset_id: int, rel: str) -> str:
    rel = (rel or "").replace("\\", "/").lstrip("/")
    if not rel:
        return ""
    return f"/api/datasets/{dataset_id}/media/{rel}"


def _parse_output_field(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            return dict(json.loads(raw))
        except json.JSONDecodeError:
            pass
    return {"text": str(raw or "")}


def rows_as_eval_config_samples(rows: list[dict], ingest: dict) -> list[dict]:
    pf = ingest.get("prompt_field") or "instruction"
    tf = ingest.get("target_field") or "output"
    out = []
    for row in rows:
        if isinstance(pf, list):
            prompt = "\n".join(str(row.get(p, "") or "") for p in pf)
        else:
            prompt = str(row.get(pf, row.get("input", row.get("question", row.get("text", ""))) or ""))
        tgt = row.get(tf, row.get("answer", row.get("label", "")))
        if isinstance(tgt, dict):
            text = str(tgt.get("text", ""))
        else:
            text = str(tgt or "")
        item = {**row, "instruction": prompt, "output": text}
        out.append(item)
    return out


def row_to_input_and_gt(row: dict, ingest: dict, dataset_id: int | None) -> tuple[dict, dict]:
    pf = ingest.get("prompt_field") or "instruction"
    tf = ingest.get("target_field") or "output"
    img_f = ingest.get("image_field") or ""
    if isinstance(pf, list):
        text = "\n".join(str(row.get(p, "") or "") for p in pf).strip()
    else:
        text = str(row.get(pf, row.get("input", row.get("question", row.get("text", ""))) or "")).strip()

    raw_out = row.get(tf, row.get("output", row.get("answer", "")))
    gt = _parse_output_field(raw_out)

    def _media_or_url(val: str) -> str:
        s = str(val).strip()
        if s.startswith("http://") or s.startswith("https://") or s.startswith("/api/"):
            return s
        if dataset_id:
            return _media_url(dataset_id, s)
        return s

    inp: dict[str, Any] = {"text": text}
    for key, out_key in [
        ("input_image", "image"),
        ("input_audio", "audio"),
        ("input_video", "video"),
    ]:
        v = row.get(key)
        if v:
            inp[out_key] = _media_or_url(str(v))
    if img_f and row.get(img_f):
        inp["image"] = _media_or_url(str(row[img_f]))

    for k in ("image", "audio", "video"):
        if k in gt and gt[k] and not str(gt[k]).startswith("http") and not str(gt[k]).startswith("/api"):
            if dataset_id:
                gt[k] = _media_url(dataset_id, str(gt[k]))
            else:
                gt[k] = str(gt[k])

    meta: dict[str, Any] = {"source": "dataset"}
    for k in ("category", "scene", "modality"):
        if row.get(k):
            meta[k] = row[k]
    dc = ingest.get("default_category")
    if dc and "category" not in meta:
        meta["category"] = dc
    inp["_eval_meta"] = meta
    return inp, gt


def _gt_text(gt: dict) -> str:
    return str(gt.get("text") or "")


def _as_opt_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _as_opt_int(val: Any) -> int | None:
    if val is None:
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _mock_baseline_preds(samples: list[dict], config: dict) -> list[str]:
    rng = random.Random(int(config.get("seed", 42)))
    preds = []
    for s in samples:
        _, target = _get_prompt_and_target(s, config)
        if rng.random() < 0.55 and target:
            preds.append(
                target[: max(1, len(target) - rng.randint(0, 6))]
                + ("。" if target and not str(target).endswith("。") else "")
            )
        else:
            preds.append(f"[基线模拟] 长度约 {len(target)}。")
    return preds


def _mock_finetuned_preds(samples: list[dict], config: dict) -> list[str]:
    rng = random.Random(int(config.get("finetuned_seed", 43)))
    preds = []
    for s in samples:
        _, target = _get_prompt_and_target(s, config)
        if rng.random() < 0.78 and target:
            cut = max(1, len(target) - rng.randint(0, 2))
            preds.append(str(target)[:cut] + ("" if str(target).endswith("。") else "。"))
        else:
            preds.append(f"[微调模拟] {target[:80]}…" if target else "[微调模拟] 无参考。")
    return preds


def _output_json_text(pred_text: str) -> dict[str, Any]:
    return {"text": pred_text}


def _per_sample_metrics(ref: str, pred: str, metrics_enabled: list[str]) -> list[tuple[str, float]]:
    r = compute_metrics([ref], [pred], {"metrics": metrics_enabled, "strip_target": True, "lowercase": False})
    out = []
    for k, v in r.items():
        if isinstance(v, (int, float)):
            out.append((k, float(v)))
    return out


def build_mock_three_judgements(
    sid: str,
    gt: dict,
    pb: str,
    pf: str,
    mb: dict[str, float],
    mf: dict[str, float],
) -> list[EvalJudgement]:
    ref_t = _gt_text(gt)
    bleu_b = float(mb.get("bleu") or 0)
    bleu_f = float(mf.get("bleu") or 0)
    mm_b = float(mb.get("rougeL") or mb.get("rouge") or bleu_b)
    mm_f = float(mf.get("rougeL") or mf.get("rouge") or bleu_f)

    def pair_bf():
        if mm_f - mm_b > 0.05:
            return "B", 6.5, 8.0, "[Mock] 微调相对基线更接近参考文本。"
        if mm_b - mm_f > 0.05:
            return "A", 8.0, 6.5, "[Mock] 基线在该条上略优。"
        return "tie", 7.0, 7.1, "[Mock] 基线 vs 微调接近。"

    def vs_ref(pred: str, label_a: str):
        sim = len(set(pred) & set(ref_t)) / max(len(set(ref_t)), 1) if ref_t else 0.5
        if sim > 0.35:
            return "A", 8.0, 7.0, "[Mock] 输出与参考答案文本重合度较高。"
        if sim < 0.15:
            return "B", 5.0, 8.5, "[Mock] 与参考答案差异较大，参考更可信。"
        return "tie", 7.0, 7.2, "[Mock] 与参考答案部分接近。"

    w, sa, sb, rs = pair_bf()
    j1 = EvalJudgement(
        id=str(uuid.uuid4()),
        sample_id=sid,
        model_a=BASELINE,
        model_b=FINETUNED,
        winner=w,
        score_a=sa,
        score_b=sb,
        reason=rs,
        axis=AXIS_BASELINE_FINETUNED,
    )
    w2, s2a, s2b, r2 = vs_ref(pf, FINETUNED)
    j2 = EvalJudgement(
        id=str(uuid.uuid4()),
        sample_id=sid,
        model_a=FINETUNED,
        model_b=REFERENCE,
        winner=w2,
        score_a=s2a,
        score_b=s2b,
        reason=r2,
        axis=AXIS_FINETUNED_REFERENCE,
    )
    w3, s3a, s3b, r3 = vs_ref(pb, BASELINE)
    j3 = EvalJudgement(
        id=str(uuid.uuid4()),
        sample_id=sid,
        model_a=BASELINE,
        model_b=REFERENCE,
        winner=w3,
        score_a=s3a,
        score_b=s3b,
        reason=r3,
        axis=AXIS_BASELINE_REFERENCE,
    )
    return [j1, j2, j3]


async def ingest_dataset_into_task(
    db: AsyncSession,
    *,
    task_id: str,
    file_path: str,
    ingest: dict,
    run_mock_inference: bool,
    dataset_id: int | None = None,
    should_stop=None,
) -> dict[str, Any]:
    rows_raw = read_dataset_samples(file_path, int(ingest.get("max_samples") or 100))
    if not rows_raw:
        return {"ok": False, "error": "数据集文件无有效样本或不可读", "sample_count": 0}

    max_n = int(ingest.get("max_samples") or 100)
    rows_raw = rows_raw[: max(1, min(max_n, 500))]
    eval_rows = rows_as_eval_config_samples(rows_raw, ingest)
    metrics_enabled = ingest.get("metrics") or ["bleu", "rouge", "accuracy", "exact_match"]

    eval_cfg = {
        "prompt_field": "instruction",
        "target_field": "output",
        "strip_target": True,
        "seed": int(ingest.get("seed", 42)),
        "finetuned_seed": int(ingest.get("finetuned_seed", 43)),
        "max_new_tokens": ingest.get("max_new_tokens", 512),
        "temperature": ingest.get("temperature", 0.2),
        "top_p": ingest.get("top_p", 0.9),
    }

    generate_outputs = bool(run_mock_inference)
    inference_mode = "none"
    plan = None
    if generate_outputs:
        tr = await db.execute(select(EvalTask).where(EvalTask.id == task_id))
        task = tr.scalar_one_or_none()
        if task is not None:
            from app.services.eval_inference import resolve_task_inference_plan

            plan = await resolve_task_inference_plan(db, task)
            if plan.get("use_real"):
                if plan.get("error"):
                    return {"ok": False, "error": plan["error"], "sample_count": 0}
                inference_mode = "real"
            else:
                inference_mode = "mock"

    sample_subq = select(EvalSample.id).where(EvalSample.task_id == task_id)
    output_subq = select(EvalOutput.id).where(EvalOutput.sample_id.in_(sample_subq))
    await db.execute(delete(EvalHumanReview).where(EvalHumanReview.sample_id.in_(sample_subq)))
    await db.execute(delete(EvalJudgement).where(EvalJudgement.sample_id.in_(sample_subq)))
    await db.execute(delete(EvalMetric).where(EvalMetric.output_id.in_(output_subq)))
    await db.execute(delete(EvalOutput).where(EvalOutput.sample_id.in_(sample_subq)))
    await db.execute(delete(EvalSample).where(EvalSample.task_id == task_id))
    await db.flush()

    prepared: list[tuple[str, dict, dict, dict]] = []
    for i, raw in enumerate(rows_raw):
        sid = f"{task_id}-ds-{i+1:05d}"
        inp, gt = row_to_input_and_gt(raw, ingest, dataset_id)
        db.add(
            EvalSample(
                id=sid,
                task_id=task_id,
                input_json=json.dumps(inp, ensure_ascii=False),
                ground_truth_json=json.dumps(gt, ensure_ascii=False),
            )
        )
        prepared.append((sid, inp, gt, eval_rows[i] if i < len(eval_rows) else {"instruction": inp.get("text", ""), "output": ""}))
    await db.commit()

    async def _stop() -> bool:
        if should_stop is not None:
            return bool(await should_stop())
        return await ingest_was_stopped(task_id)

    def _store(sid: str, gt: dict, pb: str, pf: str, bm: dict, fm: dict) -> None:
        ref = _gt_text(gt)
        oid_b = str(uuid.uuid4())
        oid_f = str(uuid.uuid4())
        db.add(
            EvalOutput(
                id=oid_b,
                sample_id=sid,
                model_name=BASELINE,
                output_json=json.dumps(_output_json_text(pb), ensure_ascii=False),
                latency=_as_opt_float(bm.get("latency")),
                tokens=_as_opt_int(bm.get("tokens")),
            )
        )
        db.add(
            EvalOutput(
                id=oid_f,
                sample_id=sid,
                model_name=FINETUNED,
                output_json=json.dumps(_output_json_text(pf), ensure_ascii=False),
                latency=_as_opt_float(fm.get("latency")),
                tokens=_as_opt_int(fm.get("tokens")),
            )
        )
        mb = {name: val for name, val in _per_sample_metrics(ref, pb, metrics_enabled)}
        mf = {name: val for name, val in _per_sample_metrics(ref, pf, metrics_enabled)}
        for name, val in mb.items():
            db.add(EvalMetric(id=str(uuid.uuid4()), output_id=oid_b, metric_name=name, value=val))
        for name, val in mf.items():
            db.add(EvalMetric(id=str(uuid.uuid4()), output_id=oid_f, metric_name=name, value=val))
        for judgement in build_mock_three_judgements(sid, gt, pb, pf, mb, mf):
            db.add(judgement)

    created = len(prepared)
    inferred = 0
    stopped = False
    if inference_mode in ("mock", "real"):
        complete_platform = complete_remote = dataset_image_to_data_url = None
        if inference_mode == "real":
            from app.services.eval_inference import (
                complete_platform,
                complete_remote,
                dataset_image_to_data_url,
            )
        for i, (sid, inp, gt, row) in enumerate(prepared):
            if await _stop():
                stopped = True
                break
            if inference_mode == "mock":
                pb = _mock_baseline_preds([row], eval_cfg)[0]
                pf = _mock_finetuned_preds([row], eval_cfg)[0]
                bm = {"latency": 0.3 + i * 0.001, "tokens": 80 + i}
                fm = {"latency": 0.35 + i * 0.001, "tokens": 90 + i}
            else:
                prompt = str(inp.get("text") or "")
                image = dataset_image_to_data_url(inp.get("image"))
                if plan.get("baseline_platform"):
                    bres = await complete_platform(plan["baseline_platform"], prompt, eval_cfg, image_data_url=image)
                else:
                    bres = await complete_remote(plan["baseline_remote"], prompt, eval_cfg, image_data_url=image)
                fres = await complete_platform(plan["finetuned"], prompt, eval_cfg, image_data_url=image)
                pb = bres.get("text") or ""
                pf = fres.get("text") or ""
                bm = {"latency": bres.get("latency"), "tokens": bres.get("tokens")}
                fm = {"latency": fres.get("latency"), "tokens": fres.get("tokens")}
            _store(sid, gt, pb, pf, bm, fm)
            await db.commit()
            inferred += 1

    await recompute_summary(db, task_id)
    await db.commit()
    return {
        "ok": True,
        "stopped": stopped,
        "sample_count": created,
        "inferred_count": inferred,
        "mock_inference": inference_mode == "mock",
        "inference_mode": inference_mode,
    }


async def ingest_was_stopped(task_id: str) -> bool:
    """停止接口把状态写成 failed 后，灌入循环在下一条样本前退出。"""
    from app.database import async_session

    async with async_session() as session:
        status = (
            await session.execute(select(EvalTask.status).where(EvalTask.id == task_id))
        ).scalar_one_or_none()
    if status is None:
        return True
    return status in ("failed", "cancelled")


async def recover_orphaned_ingests() -> int:
    """启动时把所属进程已经不在的灌入任务标成失败，并保留已落盘样本。"""
    from sqlalchemy import update

    from app.database import async_session
    from app.services.evaluation_runner import pid_alive

    count = 0
    async with async_session() as db:
        rows = (
            await db.execute(select(EvalTask).where(EvalTask.status == "ingesting"))
        ).scalars().all()
        for row in rows:
            if pid_alive(getattr(row, "runner_pid", None)):
                continue
            updated = await db.execute(
                update(EvalTask)
                .where(EvalTask.id == row.id, EvalTask.status == "ingesting")
                .values(
                    status="failed",
                    status_message="灌入进程已退出，已保留已落盘的样本",
                    runner_pid=None,
                )
            )
            if not updated.rowcount:
                continue
            await recompute_summary(db, row.id)
            count += 1
        await db.commit()
    return count
