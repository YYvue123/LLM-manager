"""评估用真实推理：平台已部署模型（Xinference）与远程 OpenAI 兼容接口。"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import FinetunedModel, PromptTemplate, RemoteLlmConfig
from app.services.real_model_env import chat_completion


def completion_text(payload: dict[str, Any] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    choices = payload.get("choices") or []
    if not choices:
        return ""
    content = (choices[0].get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and part.get("type") == "text":
                parts.append(str(part.get("text") or ""))
        return "".join(parts)
    return str(content or "")


def serving_name_of(model: FinetunedModel) -> str:
    name = (getattr(model, "serving_name", None) or "").strip()
    if name:
        return name
    raw = getattr(model, "deploy_config_json", None) or "{}"
    try:
        cfg = json.loads(raw) if isinstance(raw, str) else (raw or {})
    except Exception:
        cfg = {}
    if isinstance(cfg, dict):
        return str(cfg.get("model_uid") or "").strip()
    return ""


def inference_target_ready(target: dict[str, Any] | None) -> bool:
    return bool(target and target.get("deployed") and (target.get("serving_name") or "").strip())


def generation_kwargs_from_eval_config(config: dict[str, Any] | None) -> dict[str, Any]:
    config = config or {}
    out: dict[str, Any] = {}
    if config.get("temperature") is not None:
        out["temperature"] = float(config["temperature"])
    max_new = config.get("max_new_tokens") or config.get("max_tokens")
    if max_new:
        out["max_tokens"] = int(max_new)
    if config.get("top_p") is not None:
        out["top_p"] = float(config["top_p"])
    return out


def sample_image_ref(sample: dict[str, Any] | None) -> str | None:
    if not isinstance(sample, dict):
        return None
    for key in ("image", "input_image", "image_url"):
        val = sample.get(key)
        if val:
            return str(val)
    return None


def dataset_image_to_data_url(image_ref: str | None) -> str | None:
    """将平台数据集本地图片转为 data URL；远程 http(s) 不拉取。"""
    if not image_ref:
        return None
    ref = str(image_ref).strip()
    if not ref:
        return None
    if ref.startswith("data:image/"):
        from app.services.inference_image import validate_image_data_url

        try:
            return validate_image_data_url(ref)
        except ValueError:
            return None
    if ref.startswith("http://") or ref.startswith("https://"):
        return None

    rel = ""
    marker = "/media/"
    if "/api/datasets/" in ref and marker in ref:
        rel = ref.split(marker, 1)[1]
    elif not ref.startswith("/api/"):
        rel = ref.lstrip("/")
    rel = (rel or "").replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/"):
        return None

    base = Path(settings.UPLOAD_DIR).resolve()
    full = (base / rel).resolve()
    try:
        full.relative_to(base)
    except ValueError:
        return None
    if not full.is_file():
        return None

    suffix = full.suffix.lower().lstrip(".")
    mime = {"png": "png", "jpg": "jpeg", "jpeg": "jpeg", "webp": "webp"}.get(suffix)
    if not mime:
        return None
    raw = full.read_bytes()
    import base64

    encoded = base64.b64encode(raw).decode("ascii")
    data_url = f"data:image/{mime};base64,{encoded}"
    from app.services.inference_image import validate_image_data_url

    try:
        return validate_image_data_url(data_url)
    except ValueError:
        return None


async def resolve_platform_inference_target(db: AsyncSession, model_id: int | None) -> dict[str, Any] | None:
    if model_id is None:
        return None
    r = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    model = r.scalar_one_or_none()
    if not model:
        return None
    system_prompt = ""
    template_id = getattr(model, "prompt_template_id", None)
    if template_id:
        tr = await db.execute(select(PromptTemplate).where(PromptTemplate.id == template_id))
        tmpl = tr.scalar_one_or_none()
        if tmpl:
            system_prompt = tmpl.system_prompt or ""
    return {
        "model_id": model.id,
        "name": model.name,
        "deployed": bool(model.deployed),
        "serving_name": serving_name_of(model),
        "hardware_type": getattr(model, "hardware_type", None) or "nvidia",
        "system_prompt": system_prompt,
    }


def remote_config_as_target(cfg: RemoteLlmConfig) -> dict[str, Any]:
    extra = {}
    try:
        extra = json.loads(cfg.extra_headers_json or "{}")
    except Exception:
        extra = {}
    if not isinstance(extra, dict):
        extra = {}
    return {
        "id": cfg.id,
        "name": cfg.name,
        "base_url": (cfg.base_url or "").strip().rstrip("/"),
        "api_key": cfg.api_key or "",
        "model": (cfg.model or "").strip() or "gpt-4o-mini",
        "extra_headers": extra,
    }


async def resolve_task_inference_plan(db: AsyncSession, task) -> dict[str, Any]:
    """根据对比评估任务绑定决定走真实推理还是 Mock。"""
    finetuned = await resolve_platform_inference_target(db, getattr(task, "finetuned_model_id", None))
    baseline_platform = await resolve_platform_inference_target(db, getattr(task, "baseline_model_id", None))
    remote = None
    rlc_id = getattr(task, "remote_llm_config_id", None)
    if rlc_id:
        cr = await db.execute(select(RemoteLlmConfig).where(RemoteLlmConfig.id == rlc_id))
        cfg = cr.scalar_one_or_none()
        if cfg:
            remote = remote_config_as_target(cfg)

    bound = bool(finetuned or baseline_platform or remote)
    error = None
    if bound:
        if not inference_target_ready(finetuned):
            error = "待评估微调模型未部署或缺少 serving 名称，请先部署后再灌入真实推理。"
        elif baseline_platform is not None:
            if not inference_target_ready(baseline_platform):
                error = "基线微调模型未部署或缺少 serving 名称，请先部署后再灌入真实推理。"
        elif remote is None or not (remote.get("base_url") or "").strip():
            error = "基线为远程大模型时请选择远程配置，否则无法进行真实对比推理。"
        elif not (remote.get("model") or "").strip():
            error = "远程基线配置缺少模型名。"

    return {
        "use_real": bound,
        "error": error,
        "finetuned": finetuned,
        "baseline_platform": baseline_platform,
        "baseline_remote": remote,
    }


async def complete_platform(
    target: dict[str, Any],
    prompt: str,
    config: dict[str, Any] | None = None,
    image_data_url: str | None = None,
) -> dict[str, Any]:
    gen = generation_kwargs_from_eval_config(config)
    t0 = time.perf_counter()
    completion = await chat_completion(
        target["serving_name"],
        prompt,
        target.get("system_prompt") or "",
        image_data_url=image_data_url,
        vendor=target.get("hardware_type") or "nvidia",
        **gen,
    )
    usage = completion.get("usage") or {}
    return {
        "text": completion_text(completion),
        "latency": time.perf_counter() - t0,
        "tokens": usage.get("completion_tokens") or usage.get("total_tokens"),
    }


async def complete_remote(
    remote: dict[str, Any],
    prompt: str,
    config: dict[str, Any] | None = None,
    image_data_url: str | None = None,
) -> dict[str, Any]:
    base = (remote.get("base_url") or "").strip().rstrip("/")
    if not base:
        raise ValueError("远程配置 base_url 为空")
    url = f"{base}/chat/completions"
    headers: dict[str, str] = {"Content-Type": "application/json"}
    key = (remote.get("api_key") or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    extra = remote.get("extra_headers") or {}
    if isinstance(extra, dict):
        for k, v in extra.items():
            if isinstance(k, str) and isinstance(v, str):
                headers[k] = v
    content: Any = prompt
    if image_data_url:
        content = [
            {"type": "image_url", "image_url": {"url": image_data_url}},
            {"type": "text", "text": prompt},
        ]
    payload: dict[str, Any] = {
        "model": (remote.get("model") or "").strip() or "gpt-4o-mini",
        "messages": [{"role": "user", "content": content}],
    }
    payload.update(generation_kwargs_from_eval_config(config))
    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=180.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        completion = resp.json()
    usage = completion.get("usage") or {} if isinstance(completion, dict) else {}
    return {
        "text": completion_text(completion if isinstance(completion, dict) else {}),
        "latency": time.perf_counter() - t0,
        "tokens": usage.get("completion_tokens") or usage.get("total_tokens"),
    }
