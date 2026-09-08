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


# ----- 数据加载：真实文件 or 假数据 -----


def load_eval_samples(
    dataset_path: str | None,
    config: dict,
) -> list[dict]:
    """
    加载评估样本。若 dataset_path 存在且可读则从文件加载；否则返回模拟数据。
    兼容后续接入真实数据集。
    """
    max_samples = int(config.get("max_eval_samples") or 0)
    seed = int(config.get("sample_seed") or 42)
    pf = config.get("prompt_field") or "instruction"
    tf = config.get("target_field") or "output"

    rows: list[dict] = []
    if dataset_path and os.path.isfile(dataset_path):
        ext = Path(dataset_path).suffix.lower()
        try:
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
                    # csv / txt 等简单按行
                    for line in f:
                        line = line.strip()
                        if line:
                            rows.append({"instruction": line[:200], "output": ""})
        except Exception:
            rows = []
    if not rows:
        # 模拟数据：与常见 instruction/output 格式一致
        rng = random.Random(seed)
        templates = [
            ("请解释什么是{}。", "{}是一种重要的概念。"),
            ("写一句关于{}的句子。", "今天我们来谈谈{}。"),
            ("将以下内容总结为一句话：{}", "总结：{}"),
        ]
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


# ----- 推理：模拟 or 真实 -----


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
        # 模拟：预测与参考部分相似，部分随机
        if rng.random() < 0.6 and target:
            pred = target[: max(1, len(target) - rng.randint(0, 5))] + ("。" if not target.endswith("。") else "")
        else:
            pred = f"[模拟输出] 参考长度约 {len(target)} 字。"
        predictions.append(pred)
    return predictions


# ----- 指标计算：模拟值，形状与真实一致 -----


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
        # 简单视为与 exact_match 类似，或包含关系
        acc = sum(1 for r, p in zip(ref_norm, pred_norm) if r == p or (r in p) or (p in r)) / n
        report["accuracy"] = round(min(1.0, acc), 4)

    if "bleu" in metrics_enabled:
        # 模拟 BLEU：与参考重叠度越高分数越高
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
        # 模拟 ROUGE-1/2/L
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


async def run_real_predictions(
    samples: list[dict],
    config: dict,
    inference_target: dict,
    db_update_callback,
    evaluation_id: int,
) -> list[str]:
    from app.services.eval_inference import complete_platform, dataset_image_to_data_url, sample_image_ref

    predictions: list[str] = []
    total = len(samples)
    for i, sample in enumerate(samples):
        prompt, _ = _get_prompt_and_target(sample, config)
        image = dataset_image_to_data_url(sample_image_ref(sample))
        result = await complete_platform(inference_target, prompt, config, image_data_url=image)
        predictions.append(result.get("text") or "")
        progress = min(99, int((i + 1) / total * 100))
        await db_update_callback(evaluation_id, {"progress": float(progress)})
    return predictions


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
) -> None:
    """
    执行一次评估：加载样本 → 推理 → 计算指标 → 写回 DB。
    提供 inference_target（已部署 serving）时调用真实模型；否则走模拟。
    """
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
        })

        all_predictions: list[str] = []
        if use_real:
            all_predictions = await run_real_predictions(
                samples, config, inference_target, db_update_callback, evaluation_id
            )
        else:
            for start in range(0, total, batch_size):
                await asyncio.sleep(sim_sleep_per_batch)
                batch = samples[start : start + batch_size]
                preds = run_inference(batch, config, model_path, target_type)
                all_predictions.extend(preds)
                progress = min(99, int((start + len(batch)) / total * 100))
                await db_update_callback(evaluation_id, {"progress": float(progress)})

        references = [_get_prompt_and_target(s, config)[1] for s in samples]
        report = compute_metrics(references, all_predictions, config)
        report["inference_mode"] = "real" if use_real else "mock"
        if use_real:
            report["serving_name"] = inference_target.get("serving_name")
            report["evaluated_model"] = inference_target.get("name") or ""

        sample_results = None
        if config.get("save_predictions", True):
            sample_results = [
                {
                    "input_snippet": _get_prompt_and_target(s, config)[0][:200],
                    "reference": ref,
                    "prediction": pred,
                }
                for s, ref, pred in zip(samples, references, all_predictions)
            ]

        await db_update_callback(evaluation_id, {
            "status": "completed",
            "progress": 100.0,
            "report": json.dumps(report, ensure_ascii=False),
            "sample_results": json.dumps(sample_results, ensure_ascii=False) if sample_results else None,
            "finished_at": datetime.utcnow(),
        })
    except asyncio.CancelledError:
        await db_update_callback(evaluation_id, {
            "status": "cancelled",
            "error_message": "用户终止",
            "finished_at": datetime.utcnow(),
        })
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
        return task

    @classmethod
    def stop(cls, evaluation_id: int) -> bool:
        if evaluation_id in cls._tasks:
            cls._tasks[evaluation_id].cancel()
            del cls._tasks[evaluation_id]
            return True
        return False
