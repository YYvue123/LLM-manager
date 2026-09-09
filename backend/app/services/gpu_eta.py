"""Estimate when a GPU occupied by training or serving will free."""
from __future__ import annotations

import json
from datetime import datetime, timedelta


def _parse_config(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _estimate_minutes_from_config(config: dict, sample_count: int | None = None) -> float | None:
    cfg = _parse_config(config)
    try:
        model_size_gb = float(cfg.get("model_size_gb") or cfg.get("size_gb") or 7)
        batch_size = int(cfg.get("per_device_train_batch_size") or cfg.get("batch_size") or 4)
        grad_accum = int(cfg.get("gradient_accumulation_steps") or cfg.get("grad_accum") or 4)
        epochs = int(cfg.get("num_train_epochs") or cfg.get("epochs") or 3)
        gpu_count = max(1, int(cfg.get("gpu_count") or 1))
        samples = int(sample_count or cfg.get("sample_count") or 1000)
    except (TypeError, ValueError):
        return None
    effective_batch = max(1, batch_size * grad_accum * gpu_count)
    steps = max(1, int((samples / effective_batch) * epochs))
    sec_per_step = 2.5 * (max(model_size_gb, 0.5) / 7.0) ** 0.6
    if cfg.get("gradient_checkpointing"):
        sec_per_step *= 1.2
    return round(steps * sec_per_step / 60, 1)


def _format_at(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat() + "Z"


def estimate_task_release(
    *,
    now: datetime | None = None,
    status: str,
    progress: float | None,
    started_at: datetime | None,
    training_config: dict | str | None = None,
    sample_count: int | None = None,
) -> dict:
    now = now or datetime.utcnow()
    status = (status or "").lower()
    progress = float(progress or 0)
    planned = _estimate_minutes_from_config(training_config, sample_count)

    if status in {"finalizing", "stopping"}:
        eta = now + timedelta(minutes=3)
        return {"eta_at": _format_at(eta), "eta_label": "即将释放（保存/停止中）", "eta_minutes": 3}

    if status in {"pending", "preparing"}:
        if planned:
            eta = now + timedelta(minutes=planned)
            return {
                "eta_at": _format_at(eta),
                "eta_label": f"排队中，预计训练约 {planned} 分钟",
                "eta_minutes": planned,
            }
        return {"eta_at": None, "eta_label": "排队中，等待开始", "eta_minutes": None}

    if status == "running":
        if started_at and progress >= 3:
            elapsed = max(1.0, (now - started_at).total_seconds())
            remaining = elapsed * (100 - min(progress, 99.5)) / progress
            eta = now + timedelta(seconds=remaining)
            mins = round(remaining / 60, 1)
            return {
                "eta_at": _format_at(eta),
                "eta_label": f"约 {mins} 分钟后释放" if mins >= 1 else "即将释放",
                "eta_minutes": mins,
            }
        if planned and started_at:
            remaining = max(1.0, planned * 60 - (now - started_at).total_seconds())
            eta = now + timedelta(seconds=remaining)
            mins = round(remaining / 60, 1)
            return {
                "eta_at": _format_at(eta),
                "eta_label": f"约 {mins} 分钟后释放（按计划）",
                "eta_minutes": mins,
            }
        if planned:
            return {
                "eta_at": _format_at(now + timedelta(minutes=planned)),
                "eta_label": f"训练中，计划约 {planned} 分钟",
                "eta_minutes": planned,
            }
        return {"eta_at": None, "eta_label": "训练中，待进度更新", "eta_minutes": None}

    return {"eta_at": None, "eta_label": "", "eta_minutes": None}


def estimate_model_release() -> dict:
    return {"eta_at": None, "eta_label": "占用至停止部署", "eta_minutes": None}
