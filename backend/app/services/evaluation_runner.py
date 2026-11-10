"""
模型评估执行器：已部署模型走真实 Xinference 推理；未提供 serving 目标时回退模拟。
"""
from __future__ import annotations

import asyncio
import json
import os
import random
from pathlib import Path
from datetime import datetime
from typing import Any

from app.config import settings


# ----- 默认评估配置（与设计文档一致） -----
DEFAULT_EVAL_CONFIG = {
    "metrics": ["bleu", "rouge", "accuracy", "exact_match", "length_ratio"],
    "max_new_tokens": 512,
    "temperature": 0.7,
    "top_p": 1.0,
    "top_k": 0,
    "do_sample": True,
    "num_beams": 1,
    "repetition_penalty": 1.1,
    "length_penalty": 1.0,
    "prompt_field": "instruction",
    "target_field": "output",
    "max_eval_samples": 0,
    "sample_seed": 42,
    "batch_size": 8,
    "device": "cuda",
    "seed": 42,
    "strip_target": True,
    "lowercase": False,
    "save_predictions": True,
}


def _get_prompt_and_target(sample: dict, config: dict) -> tuple[str, str]:
    """从单条样本中按配置取出 prompt 与 target。"""
    pf = config.get("prompt_field") or "instruction"
    tf = config.get("target_field") or "output"
    if isinstance(pf, list):
        parts = [str(sample.get(p, "")) for p in pf]
        prompt = "\n".join(parts)
    else:
        prompt = str(sample.get(pf, sample.get("input", "")))
    target = str(sample.get(tf, sample.get("output", "")))
    if config.get("strip_target", True):
        prompt, target = prompt.strip(), target.strip()
    return prompt, target


def _pairs_from_record(record: dict) -> list[dict]:
    """把 train.json 的多轮对话展开成 instruction/output。"""
    turns = record.get("conversations")
    if not isinstance(turns, list):
        return [record]
    image = record.get("image") if isinstance(record.get("image"), str) else None
    rows: list[dict] = []
    for index in range(0, len(turns) - 1, 2):
        human = turns[index] if isinstance(turns[index], dict) else {}
        gpt = turns[index + 1] if isinstance(turns[index + 1], dict) else {}
        prompt = str(human.get("value") or "").replace("<image>", "").strip()
        answer = str(gpt.get("value") or "").strip()
        row = {"instruction": prompt, "output": answer}
        if image and index == 0:
            row["image"] = image
        rows.append(row)
    return rows


def _load_dataset_rows(dataset_path: str) -> list[dict]:
    ext = Path(dataset_path).suffix.lower()
    if ext == ".zip":
        from app.services.tinyllava_data import inspect_zip

        rows: list[dict] = []
        for sample in inspect_zip(Path(dataset_path)):
            rows.extend(_pairs_from_record(sample))
        return rows
    rows = []
    with open(dataset_path, "r", encoding="utf-8", errors="ignore") as f:
        if ext == ".jsonl":
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        elif ext == ".json":
            data = json.load(f)
            rows = data if isinstance(data, list) else [data]
        else:
            for line in f:
                line = line.strip()
                if line:
                    rows.append({"instruction": line[:200], "output": ""})
    return rows


def load_eval_samples(
    dataset_path: str | None,
    config: dict,
) -> list[dict]:
    """
    加载评估样本。文件存在时只使用文件内容；路径为空时才回退模拟数据。
    ZIP 读取根目录 train.json，不再把压缩包字节当成一行一条样本。
    """
    max_samples = int(config.get("max_eval_samples") or 0)
    seed = int(config.get("sample_seed") or 42)

    if dataset_path and os.path.isfile(dataset_path):
        rows = _load_dataset_rows(dataset_path)
        if not rows:
            return []
    else:
        rng = random.Random(seed)
        templates = [
            ("请解释什么是{}。", "{}是一种重要的概念。"),
            ("写一句关于{}的句子。", "今天我们来谈谈{}。"),
            ("将以下内容总结为一句话：{}", "总结：{}"),
        ]
        rows = []
        for i in range(20):
            t = templates[i % len(templates)]
            word = f"主题{i}"
            rows.append({
                "instruction": t[0].format(word),
                "input": "",
                "output": t[1].format(word),
            })
    if max_samples > 0 and len(rows) > max_samples:
        rng = random.Random(seed)
        rows = rng.sample(rows, max_samples)
    return rows


def run_inference(
    samples: list[dict],
    config: dict,
    model_path: str | None,
    target_type: str,
) -> list[str]:
    """无真实 serving 时的模拟预测，仅用于未绑定已部署模型的演示路径。"""
    rng = random.Random(int(config.get("seed") or 42))
    predictions: list[str] = []
    for s in samples:
        _, target = _get_prompt_and_target(s, config)
        if rng.random() < 0.6 and target:
            pred = target[: max(1, len(target) - rng.randint(0, 5))] + ("。" if not target.endswith("。") else "")
        else:
            pred = f"[模拟输出] 参考长度约 {len(target)} 字。"
        predictions.append(pred)
    return predictions


def compute_metrics(
    references: list[str],
    predictions: list[str],
    config: dict,
) -> dict[str, Any]:
    """
    计算 BLEU、ROUGE、accuracy、exact_match、length_ratio 等。
    当前为模拟值（基于简单规则），后续可接入 nltk、rouge-score、bert-score 等。
    """
    metrics_enabled = config.get("metrics") or ["bleu", "rouge", "accuracy", "exact_match", "length_ratio"]
    strip = config.get("strip_target", True)
    lower = config.get("lowercase", False)
    n = len(references)
    if n == 0:
        return {}

    def _norm(s: str) -> str:
        s = s.strip() if strip else s
        return s.lower() if lower else s

    ref_norm = [_norm(r) for r in references]
    pred_norm = [_norm(p) for p in predictions]

    report: dict[str, Any] = {}

    if "exact_match" in metrics_enabled:
        em = sum(1 for r, p in zip(ref_norm, pred_norm) if r == p) / n
        report["exact_match"] = round(em, 4)

    if "accuracy" in metrics_enabled:
        acc = sum(1 for r, p in zip(ref_norm, pred_norm) if r == p or (r in p) or (p in r)) / n
        report["accuracy"] = round(min(1.0, acc), 4)

    if "bleu" in metrics_enabled:
        bleu_scores = []
        for r, p in zip(ref_norm, pred_norm):
            if not r:
                bleu_scores.append(0.0)
                continue
            r_chars = set(r)
            p_chars = set(p)
            overlap = len(r_chars & p_chars) / max(len(r_chars), 1)
            bleu_scores.append(round(overlap * 0.95, 4))
        report["bleu"] = round(sum(bleu_scores) / len(bleu_scores), 4)

    if "rouge" in metrics_enabled:
        r1, r2, rl = [], [], []
        for r, p in zip(ref_norm, pred_norm):
            rw, pw = r.split(), p.split()
            if not rw:
                r1.append(0); r2.append(0); rl.append(0)
                continue
            c1 = sum(1 for w in rw if w in pw)
            r1.append(c1 / len(rw))
            r2.append(min(1.0, c1 / max(len(rw), 1) * 1.1))
            rl.append(min(1.0, c1 / max(len(rw), 1) * 0.9))
        report["rouge1"] = round(sum(r1) / len(r1), 4)
        report["rouge2"] = round(sum(r2) / len(r2), 4)
        report["rougeL"] = round(sum(rl) / len(rl), 4)

    if "length_ratio" in metrics_enabled:
        ratios = [len(p) / max(len(r), 1) for r, p in zip(references, predictions)]
        report["length_ratio_mean"] = round(sum(ratios) / len(ratios), 4)
        report["length_ratio_std"] = round((sum((x - sum(ratios) / len(ratios)) ** 2 for x in ratios) / len(ratios)) ** 0.5, 4)

    if "perplexity" in metrics_enabled:
        report["perplexity"] = round(2.5 + random.Random(42).random() * 1.5, 2)

    return report


def _prediction_rows(samples: list[dict], predictions: list[str], config: dict) -> list[dict]:
    rows = []
    for sample, pred in zip(samples, predictions):
        prompt, reference = _get_prompt_and_target(sample, config)
        rows.append({
            "input_snippet": prompt[:200],
            "reference": reference,
            "prediction": pred,
        })
    return rows


def _config_from_saved(eval_config) -> dict:
    raw = eval_config
    if isinstance(eval_config, str):
        try:
            raw = json.loads(eval_config or "{}")
        except Exception:
            raw = {}
    if not isinstance(raw, dict):
        raw = {}
    return {**DEFAULT_EVAL_CONFIG, **raw}


def terminal_update_from_saved(sample_results, eval_config, *, reason: str) -> dict:
    """用已经落盘的样本生成终止报告。没有落盘结果时不编造指标。"""
    config = _config_from_saved(eval_config)
    rows: list[dict] = []
    if sample_results:
        try:
            parsed = json.loads(sample_results) if isinstance(sample_results, str) else sample_results
        except Exception:
            parsed = []
        if isinstance(parsed, list):
            rows = [row for row in parsed if isinstance(row, dict)]
    if rows:
        references = [str(row.get("reference") or "") for row in rows]
        predictions = [str(row.get("prediction") or "") for row in rows]
        report = compute_metrics(references, predictions, config)
        report["evaluated_samples"] = len(rows)
        report["partial"] = True
        message = f"{reason}，报告依据已落盘的 {len(rows)} 条样本生成"
    else:
        report = {
            "partial": True,
            "evaluated_samples": 0,
            "unavailable_reason": "已完成的推理结果未写入数据库，无法计算指标",
        }
        message = f"{reason}。已完成的推理结果未写入数据库，无法计算指标"
    data = {
        "status": "cancelled",
        "error_message": message[:500],
        "report": json.dumps(report, ensure_ascii=False),
        "finished_at": datetime.utcnow(),
    }
    if not rows:
        data["progress"] = 0.0
    return data


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError):
        return False
    return True


async def recover_orphaned_evaluations() -> int:
    """启动时结束所属进程已经不在的运行中评估，并按已落盘样本出报告。"""
    from sqlalchemy import select, update

    from app.database import async_session
    from app.models.model_evaluation import ModelEvaluation
    from app.models.notification import Notification

    count = 0
    async with async_session() as db:
        result = await db.execute(select(ModelEvaluation).where(ModelEvaluation.status == "running"))
        for row in result.scalars().all():
            if pid_alive(getattr(row, "runner_pid", None)):
                continue
            data = terminal_update_from_saved(row.sample_results, row.eval_config, reason="评估进程已退出")
            updated = await db.execute(
                update(ModelEvaluation)
                .where(ModelEvaluation.id == row.id, ModelEvaluation.status == "running")
                .values(**data)
            )
            if not updated.rowcount:
                continue
            count += 1
            if row.created_by:
                db.add(Notification(
                    user_id=row.created_by,
                    title="评估已取消",
                    message=(data["error_message"] or row.name or f"评估 #{row.id}")[:1000],
                    type="warning",
                ))
        await db.commit()
    return count


async def run_evaluation(
    evaluation_id: int,
    eval_config: dict,
    dataset_path: str | None,
    model_path: str | None,
    target_type: str,
    db_update_callback,
    *,
    sim_sleep_per_batch: float = 0.15,
    inference_target: dict | None = None,
    should_cancel=None,
) -> None:
    """
    执行一次评估：加载样本 → 推理 → 计算指标 → 写回 DB。
    提供 inference_target（已部署 serving）时调用真实模型；否则走模拟。
    停止或进程退出前，已完成的样本会写入报告。
    """
    all_predictions: list[str] = []
    samples: list[dict] = []
    config: dict = {}
    total = 0
    use_real = False

    async def _checkpoint() -> None:
        if total <= 0:
            return
        progress = min(99, int(len(all_predictions) / total * 100))
        payload: dict[str, Any] = {"progress": float(progress)}
        if config.get("save_predictions", True):
            payload["sample_results"] = json.dumps(
                _prediction_rows(samples[: len(all_predictions)], all_predictions, config),
                ensure_ascii=False,
            )
        await db_update_callback(evaluation_id, payload)

    async def _persist(status: str, *, partial: bool) -> None:
        paired = samples[: len(all_predictions)]
        rows = _prediction_rows(paired, all_predictions, config)
        report = compute_metrics(
            [row["reference"] for row in rows],
            [row["prediction"] for row in rows],
            config,
        ) if rows else {}
        report["evaluated_samples"] = len(rows)
        report["total_samples"] = total
        report["partial"] = partial
        report["inference_mode"] = "real" if use_real else "mock"
        if use_real and inference_target:
            report["serving_name"] = inference_target.get("serving_name")
            report["evaluated_model"] = inference_target.get("name") or ""
        payload: dict[str, Any] = {
            "status": status,
            "progress": 100.0 if status == "completed" else float(min(99, int(len(rows) / total * 100)) if total else 0),
            "report": json.dumps(report, ensure_ascii=False),
            "finished_at": datetime.utcnow(),
        }
        if config.get("save_predictions", True):
            payload["sample_results"] = json.dumps(rows, ensure_ascii=False)
        if status == "cancelled":
            if rows:
                payload["error_message"] = f"评估已终止，报告依据已完成的 {len(rows)} 条样本生成"[:500]
            else:
                payload["error_message"] = "评估已终止。已完成的推理结果未写入数据库，无法计算指标"[:500]
        await db_update_callback(evaluation_id, payload)

    try:
        config = {**DEFAULT_EVAL_CONFIG, **eval_config}
        samples = load_eval_samples(dataset_path, config)
        if not samples:
            await db_update_callback(evaluation_id, {
                "status": "failed",
                "error_message": "无有效评估样本",
                "progress": 0,
                "finished_at": datetime.utcnow(),
            })
            return
        total = len(samples)
        batch_size = max(1, int(config.get("batch_size") or 8))
        use_real = bool(inference_target and inference_target.get("serving_name"))

        await db_update_callback(evaluation_id, {
            "status": "running",
            "progress": 0,
            "started_at": datetime.utcnow(),
            "runner_pid": os.getpid(),
        })

        stopped = False
        if use_real:
            from app.services.eval_inference import complete_platform, dataset_image_to_data_url, sample_image_ref

            for sample in samples:
                if should_cancel and await should_cancel():
                    stopped = True
                    break
                prompt, _ = _get_prompt_and_target(sample, config)
                image = dataset_image_to_data_url(sample_image_ref(sample))
                result = await complete_platform(inference_target, prompt, config, image_data_url=image)
                all_predictions.append(result.get("text") or "")
                if len(all_predictions) % batch_size == 0 or len(all_predictions) == total:
                    await _checkpoint()
        else:
            for start in range(0, total, batch_size):
                if should_cancel and await should_cancel():
                    stopped = True
                    break
                await asyncio.sleep(sim_sleep_per_batch)
                batch = samples[start : start + batch_size]
                all_predictions.extend(run_inference(batch, config, model_path, target_type))
                await _checkpoint()

        if not stopped and should_cancel and await should_cancel():
            stopped = True
        if stopped:
            await _persist("cancelled", partial=True)
            return
        await _persist("completed", partial=False)
    except asyncio.CancelledError:
        await asyncio.shield(_persist("cancelled", partial=True))
        raise
    except Exception as e:
        await db_update_callback(evaluation_id, {
            "status": "failed",
            "error_message": str(e)[:500],
            "finished_at": datetime.utcnow(),
        })


class EvaluationRunner:
    """持有运行中的评估任务，支持取消"""
    _tasks: dict[int, asyncio.Task] = {}

    @classmethod
    def start(cls, evaluation_id: int, db_update_callback, **kwargs) -> asyncio.Task:
        task = asyncio.create_task(
            run_evaluation(evaluation_id, db_update_callback=db_update_callback, **kwargs)
        )
        cls._tasks[evaluation_id] = task

        def _discard(_task: asyncio.Task) -> None:
            if cls._tasks.get(evaluation_id) is _task:
                cls._tasks.pop(evaluation_id, None)

        task.add_done_callback(_discard)
        return task

    @classmethod
    def stop(cls, evaluation_id: int) -> bool:
        task = cls._tasks.get(evaluation_id)
        if task is None:
            return False
        live = not task.done()
        if live:
            task.cancel()
        cls._tasks.pop(evaluation_id, None)
        return live
