from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.config import settings


def _normalize_path(value: str | Path) -> str:
    return str(Path(value).expanduser().resolve())


def hxproject_root() -> Path:
    return Path(settings.HXPROJECT_ROOT).expanduser().resolve()


def tinyllava_root() -> Path:
    return hxproject_root() / "Tinyllava_vllm"


def normalize_vendor(vendor: str | None) -> str:
    return "ascend" if str(vendor or "").strip().lower() == "ascend" else "nvidia"


def public_model_id(serving_name: str, vendor: str | None = None) -> str:
    """Platform-facing model id. Ascend keeps a suffix because both stacks reuse the same Xinference UID."""
    uid = (serving_name or "").strip()
    if normalize_vendor(vendor) == "ascend" and uid and not uid.endswith("@ascend"):
        return f"{uid}@ascend"
    return uid


def parse_public_model_id(model_id: str) -> tuple[str, str | None]:
    value = (model_id or "").strip()
    if value.endswith("@ascend"):
        return value[: -len("@ascend")], "ascend"
    if value.endswith("@nvidia"):
        return value[: -len("@nvidia")], "nvidia"
    return value, None


def runner_config_path(vendor: str | None = None) -> Path:
    if normalize_vendor(vendor) == "ascend":
        configured = (settings.HXPROJECT_RUNNER_CONFIG_ASCEND or "").strip()
        path = Path(configured).expanduser() if configured else tinyllava_root() / "run" / "models.ascend.json"
        return path.resolve()
    path = Path(settings.HXPROJECT_RUNNER_CONFIG).expanduser()
    if not path.is_file():
        for candidate in (tinyllava_root() / "run" / "models.nvidia.json", path.with_name("models.nvidia.json")):
            if candidate.is_file():
                return candidate.resolve()
    return path.resolve()


def xinference_endpoint(vendor: str | None = None) -> str:
    selected = normalize_vendor(vendor)
    configured = (
        settings.HXPROJECT_XINFERENCE_ENDPOINT_ASCEND
        if selected == "ascend"
        else settings.HXPROJECT_XINFERENCE_ENDPOINT
    )
    endpoint = (configured or "").strip()
    if endpoint:
        return endpoint.rstrip("/")
    config = load_runner_config(selected)
    server = config.get("server", {})
    explicit = str(server.get("endpoint") or "").strip()
    if explicit:
        return explicit.rstrip("/")
    default_port = 10004 if selected == "ascend" else 10003
    port = int(server.get("port") or default_port)
    return f"http://127.0.0.1:{port}"


def serving_python(vendor: str | None = None) -> str:
    if normalize_vendor(vendor) == "ascend":
        configured = (settings.ASCEND_SERVING_PYTHON or "").strip()
        if configured:
            return configured
        return str(tinyllava_root() / ".venv-ascend" / "bin" / "python")
    return str(tinyllava_root() / ".venv" / "bin" / "python")


def xinference_advertise_endpoint() -> str:
    configured = (settings.HXPROJECT_XINFERENCE_ADVERTISE_ENDPOINT or "").strip()
    if configured:
        return configured.rstrip("/")
    endpoint = xinference_endpoint()
    parsed = urlparse(endpoint)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return endpoint
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            host = sock.getsockname()[0]
    except OSError:
        host = socket.gethostbyname(socket.gethostname())
    port = parsed.port or 10003
    return f"http://{host}:{port}"


def lan_ipv4() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return socket.gethostbyname(socket.gethostname()) or "127.0.0.1"


def inference_proxy_advertise_endpoint() -> str:
    """Intranet origin of the Nginx-fronted platform API, not the gunicorn bind port."""
    configured = (settings.HXPROJECT_INFERENCE_PROXY_ENDPOINT or "").strip()
    if configured:
        return configured.rstrip("/")
    return f"http://{lan_ipv4()}"


def load_runner_config(vendor: str | None = None) -> dict[str, Any]:
    path = runner_config_path(vendor)
    if not path.is_file():
        return {"server": {}, "models": []}
    try:
        with path.open("r", encoding="utf-8") as f:
            config = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"server": {}, "models": []}
    if not isinstance(config, dict):
        return {"server": {}, "models": []}
    config.setdefault("server", {})
    config.setdefault("models", [])
    return config


def save_runner_config(config: dict[str, Any]) -> None:
    path = runner_config_path()
    with path.open("w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


def repo_path(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else tinyllava_root() / path


def _sum_weight_size_gb(model_path: str) -> float:
    path = repo_path(model_path)
    try:
        if not path.exists():
            return 0.0
        total = 0
        for pattern in ("*.safetensors", "*.bin", "*.pt"):
            for file in path.glob(pattern):
                if file.is_file():
                    total += file.stat().st_size
        return round(total / (1024 ** 3), 2)
    except OSError:
        return 0.0


def _default_vram_gb(size_gb: float, quantization: str) -> float | None:
    if size_gb <= 0:
        return None
    factor = 1.8
    if quantization == "4bit":
        factor = 0.6
    elif quantization == "8bit":
        factor = 1.0
    return round(max(size_gb * factor, 1.0), 1)


def _infer_description(model: dict[str, Any]) -> str:
    source = model.get("source", "local")
    path = model.get("model_path", "")
    alias = model.get("alias") or model.get("model_uid") or model.get("model_name") or ""
    return f"来自真实部署配置，source={source}，alias={alias}，path={path}"


def _build_deploy_config(model: dict[str, Any]) -> dict[str, Any]:
    config = {
        "source": model.get("source", "local"),
        "alias": model.get("alias"),
        "model_name": model.get("model_name"),
        "model_uid": model.get("model_uid"),
        "model_path": model.get("model_path"),
        "register_file": model.get("register_file"),
        "gpu_idx": model.get("gpu_idx", 0),
        "size_in_billions": model.get("size_in_billions"),
        "model_format": model.get("model_format", "pytorch"),
        "quantization": model.get("quantization", "none"),
        "context_length": model.get("context_length"),
        "gpu_memory_utilization": model.get("gpu_memory_utilization"),
        "limit_mm_per_prompt": model.get("limit_mm_per_prompt"),
        "enforce_eager": model.get("enforce_eager", True),
        "trust_remote_code": model.get("trust_remote_code", False),
        "generation": model.get("generation", {}),
    }
    if model.get("vllm_args"):
        config["vllm_args"] = model.get("vllm_args")
    return config


def _candidate_from_model(model: dict[str, Any], vendor: str) -> dict[str, Any] | None:
    size_map = {"0_5": 1.5, "0_6": 1.5, "3": 6.5, "8": 16.0}
    model_path = str(model.get("model_path") or "")
    quantization = str(model.get("quantization") or "none")
    size_gb = size_map.get(str(model.get("size_in_billions") or ""), 0.0)
    uid = str(model.get("model_uid") or model.get("model_name") or model.get("alias") or "")
    if not uid:
        return None
    exists = True
    if str(model.get("source", "local")) == "local" and model_path:
        try:
            exists = repo_path(model_path).exists()
        except OSError:
            exists = False
    hardware = normalize_vendor(vendor)
    alias = str(model.get("alias") or uid)
    return {
        "name": uid if hardware == "nvidia" else f"{uid}@ascend",
        "display_name": f"{alias}（{'昇腾' if hardware == 'ascend' else '英伟达'}）",
        "source_path": model_path,
        "version": "v1.0",
        "size_gb": size_gb,
        "description": _infer_description(model),
        "vram_gb": _default_vram_gb(size_gb, quantization),
        "quantization_type": "" if quantization == "none" else quantization,
        "hardware_type": hardware,
        "serving_name": uid,
        "deploy_config": _build_deploy_config(model),
        "exists": exists,
        "enabled": bool(model.get("enabled", True)),
    }


def scan_base_model_candidates() -> list[dict[str, Any]]:
    """Return models listed in the NVIDIA and Ascend runner configs."""
    items: list[dict[str, Any]] = []
    for vendor in ("nvidia", "ascend"):
        if not runner_config_path(vendor).is_file():
            continue
        config = load_runner_config(vendor)
        accelerator = (config.get("server") or {}).get("accelerator") or vendor
        for model in config.get("models") or []:
            if not isinstance(model, dict):
                continue
            item = _candidate_from_model(model, accelerator)
            if item:
                items.append(item)
    return items


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def scan_real_finetuned_models() -> list[dict[str, Any]]:
    root = hxproject_root()
    out: list[dict[str, Any]] = []
    for entry in root.iterdir():
        if not entry.is_dir():
            continue
        trainer_state = entry / "trainer_state.json"
        config_json = entry / "config.json"
        if not trainer_state.is_file() or not config_json.is_file():
            continue
        if entry.name == "Tinyllava_vllm":
            continue
        cfg = _read_json_if_exists(config_json)
        size_gb = _sum_weight_size_gb(str(entry))
        deploy_config = infer_deploy_config_for_path(str(entry))
        out.append({
            "name": entry.name,
            "root_base_name": cfg.get("_name_or_path") or entry.name,
            "version": "v1.0",
            "size_gb": size_gb or 0.0,
            "path": _normalize_path(entry),
            "lineage": entry.name,
            "description": f"从真实训练产物目录同步：{entry.name}",
            "vram_gb": _default_vram_gb(size_gb, str(deploy_config.get('quantization') or "none")),
            "quantization_type": "" if str(deploy_config.get("quantization") or "none") == "none" else str(deploy_config.get("quantization")),
            "hardware_type": "nvidia",
            "serving_name": str(deploy_config.get("model_uid") or ""),
            "deploy_config": deploy_config,
        })
    return out


def infer_deploy_config_for_path(model_path: str, fallback_name: str | None = None) -> dict[str, Any]:
    normalized = _normalize_path(model_path)
    candidates = scan_base_model_candidates()
    for item in candidates:
        path = str(item.get("source_path") or "")
        resolved = _normalize_path(repo_path(path)) if path else ""
        if resolved and resolved == normalized:
            return dict(item.get("deploy_config") or {})
    name = Path(normalized).name.lower()
    if "qwen2.5-3b" in name:
        return {
            "source": "local",
            "alias": "qwen2.5-3b",
            "model_name": "tinyllava-qwen2.5-3b-vllm",
            "model_uid": "tinyllava-qwen2.5-3b-vllm",
            "model_path": "vllm_models/tinyllava-qwen2.5-3b-llava-vllm",
            "register_file": "xinference_models/tinyllava-qwen2.5-3b-vllm.json",
            "gpu_idx": 0,
            "size_in_billions": "3",
            "model_format": "pytorch",
            "quantization": "none",
            "context_length": 3072,
            "gpu_memory_utilization": 0.65,
            "limit_mm_per_prompt": {"image": 1},
            "enforce_eager": True,
            "trust_remote_code": False,
            "generation": {"temperature": 0.0, "top_p": 1.0, "max_tokens": 1024},
        }
    if "qwen2-0.5b" in name or "0.5b" in name:
        return {
            "source": "local",
            "alias": "qwen2-0.5b",
            "model_name": "tinyllava-qwen2-0.5b-vllm",
            "model_uid": "tinyllava-qwen2-0.5b-vllm",
            "model_path": "vllm_models/tinyllava-qwen2-0.5b-llava-vllm",
            "register_file": "xinference_models/tinyllava-qwen2-0.5b-vllm.json",
            "gpu_idx": 0,
            "size_in_billions": "0_5",
            "model_format": "pytorch",
            "quantization": "none",
            "context_length": 3072,
            "gpu_memory_utilization": 0.25,
            "limit_mm_per_prompt": {"image": 1},
            "enforce_eager": True,
            "trust_remote_code": False,
            "generation": {"temperature": 0.0, "top_p": 1.0, "max_tokens": 1024},
        }
    serving_name = fallback_name or Path(normalized).name
    return {
        "source": "local",
        "alias": serving_name,
        "model_name": serving_name,
        "model_uid": serving_name,
        "model_path": normalized,
        "gpu_idx": 0,
        "model_format": "pytorch",
        "quantization": "none",
        "context_length": 4096,
        "gpu_memory_utilization": 0.85,
        "enforce_eager": True,
        "trust_remote_code": False,
        "generation": {"temperature": 0.2, "top_p": 0.9, "max_tokens": 1024},
    }


async def get_loaded_models() -> dict[str, Any]:
    """List models on both stacks. A down stack is reported in ``unreachable`` and does not hide the other."""
    data: list[dict[str, Any]] = []
    unreachable: list[str] = []
    async with httpx.AsyncClient(timeout=8.0) as client:
        for vendor in ("nvidia", "ascend"):
            try:
                resp = await client.get(f"{xinference_endpoint(vendor)}/v1/models")
                resp.raise_for_status()
                body = resp.json()
            except Exception:
                unreachable.append(vendor)
                continue
            for item in body.get("data") or []:
                if isinstance(item, dict) and item.get("id"):
                    row = dict(item)
                    row["vendor"] = vendor
                    data.append(row)
    if len(unreachable) == 2:
        raise RuntimeError("英伟达和昇腾推理服务都不可达")
    return {"data": data, "unreachable": unreachable}


def apply_system_prompt(messages: list[dict[str, Any]], system_prompt: str = "") -> list[dict[str, Any]]:
    """Apply the bound template for both standard and System-role-agnostic chat templates."""
    if not system_prompt.strip():
        return [dict(message) for message in messages]
    result = [{"role": "system", "content": system_prompt}]
    for index, message in enumerate(messages):
        if message.get("role") == "system":
            continue
        item = dict(message)
        if item.get("role") == "user" and isinstance(item.get("content"), str):
            item["content"] = (
                f"请严格遵循以下系统指令：\n{system_prompt}\n\n"
                f"用户请求：\n{item['content']}"
            )
            result.append(item)
            result.extend(dict(rest) for rest in messages[index + 1:] if rest.get("role") != "system")
            return result
        if item.get('role') == 'user' and isinstance(item.get('content'), list):
            item['content'] = [{'type': 'text', 'text': f'请严格遵循以下系统指令：\n{system_prompt}\n\n用户请求：\n'}] + [dict(part) for part in item['content']]
            result.append(item)
            result.extend(dict(rest) for rest in messages[index + 1:] if rest.get('role') != 'system')
            return result
        result.append(item)
    return result


async def chat_completion(
    model_uid: str,
    prompt: str,
    system_prompt: str = "",
    image_data_url: str | None = None,
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
    top_p: float | None = None,
    routing_user_id: int = 0,
    vendor: str | None = None,
) -> dict[str, Any]:
    content = prompt if image_data_url is None else [
        {'type': 'image_url', 'image_url': {'url': image_data_url}},
        {'type': 'text', 'text': prompt}]
    messages = apply_system_prompt([{"role": "user", "content": content}], system_prompt)
    payload = {"model": model_uid, "messages": messages}
    if model_uid.startswith("tinyllava-qwen2-task-"):
        payload.update(temperature=0.0, max_tokens=256)
    if temperature is not None:
        payload["temperature"] = temperature
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    if top_p is not None:
        payload["top_p"] = top_p
    import asyncio
    from app.services.routing_runtime import tracked_request
    timeout=max(1,min(settings.ROUTING_REQUEST_TIMEOUT_SECONDS,600))
    async with tracked_request(public_model_id(model_uid, vendor),routing_user_id):
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await asyncio.wait_for(client.post(f"{xinference_endpoint(vendor)}/v1/chat/completions", json=payload),timeout)
            resp.raise_for_status()
            return resp.json()


ASCEND_VLLM_ARGS = {"max_num_seqs": 8, "max_num_batched_tokens": 2048}


def apply_ascend_vllm_args(model_config: dict[str, Any], vendor: str | None) -> None:
    if normalize_vendor(vendor) != "ascend":
        return
    args = dict(ASCEND_VLLM_ARGS)
    extra = model_config.get("vllm_args") or {}
    if isinstance(extra, dict):
        args.update(extra)
    model_config["vllm_args"] = args


def _server_section(vendor: str | None) -> dict[str, Any]:
    selected = normalize_vendor(vendor)
    server = dict(load_runner_config(selected).get("server") or {})
    server["accelerator"] = selected
    server.setdefault("host", "127.0.0.1")
    if selected == "ascend":
        server.setdefault("port", 10004)
        server.setdefault("xinference_home", ".xinference_ascend")
        server.setdefault("startup_timeout_seconds", 120)
        server.setdefault("model_load_timeout_seconds", 300)
    else:
        server.setdefault("port", 10003)
        server.setdefault("xinference_home", ".xinference_multi")
        server.setdefault("startup_timeout_seconds", 90)
    return server


def load_ascend_env() -> dict[str, str]:
    script = tinyllava_root() / "scripts" / "ascend_env.sh"
    if not script.is_file():
        raise RuntimeError(f"未找到昇腾环境脚本：{script}")
    proc = subprocess.run(
        ["bash", "-lc", f'set -euo pipefail; set -a; source "{script}"; env -0'],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or b"").decode(errors="replace").strip()
        raise RuntimeError(detail[-500:] or "加载昇腾环境失败")
    env: dict[str, str] = {}
    for item in proc.stdout.split(b"\0"):
        if not item or b"=" not in item:
            continue
        key, value = item.split(b"=", 1)
        env[key.decode(errors="replace")] = value.decode(errors="replace")
    return env


def _runner_env(vendor: str | None) -> dict[str, str]:
    selected = normalize_vendor(vendor)
    env = os.environ.copy()
    if selected == "ascend":
        env.update(load_ascend_env())
    python = serving_python(selected)
    env["PATH"] = str(Path(python).parent) + os.pathsep + env.get("PATH", "")
    env["HXPROJECT_ROOT"] = str(hxproject_root())
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _require_python(vendor: str | None) -> str:
    python = serving_python(vendor)
    if not Path(python).is_file():
        label = "昇腾" if normalize_vendor(vendor) == "ascend" else "英伟达"
        raise RuntimeError(f"未找到{label}推理 Python：{python}")
    return python


def _run_runner(cmd: list[str], vendor: str | None, timeout: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(tinyllava_root()),
        env=_runner_env(vendor),
        capture_output=True,
        text=True,
        check=True,
        timeout=timeout,
    )


def serving_uid_is_loaded(model_uid: str, vendor: str | None = None) -> bool:
    if not (model_uid or "").strip():
        return False
    try:
        resp = httpx.get(f"{xinference_endpoint(vendor)}/v1/models", timeout=15.0)
        resp.raise_for_status()
        ids = {item.get("id") for item in (resp.json().get("data") or []) if item.get("id")}
        return model_uid in ids
    except Exception:
        return False


def format_deploy_error(text: str, fallback: str = "真实部署失败") -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return fallback
    last = lines[-1]
    if last.startswith("RuntimeError: "):
        last = last[len("RuntimeError: "):]
    if len(last) > 240:
        last = last[:237] + "..."
    return last


def _runner_script() -> str:
    return str(tinyllava_root() / "run/deploy_multi_models.py")


def terminate_serving_uid(model_uid: str, vendor: str | None = None) -> None:
    """Unload a UID even if /v1/models does not list it yet."""
    uid = str(model_uid or "").strip()
    if not uid:
        return
    selected = normalize_vendor(vendor)
    endpoint = xinference_endpoint(selected)
    try:
        httpx.delete(f"{endpoint}/v1/models/{uid}", timeout=30.0)
    except Exception:
        pass
    xinference = str(Path(serving_python(selected)).parent / "xinference")
    if not Path(xinference).is_file():
        return
    try:
        subprocess.run(
            [xinference, "terminate", "--endpoint", endpoint, "--model-uid", uid],
            cwd=str(tinyllava_root()),
            env=_runner_env(selected),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def cleanup_failed_serving(model_uid: str, gpu_idx: int | None = None, vendor: str | None = None) -> bool:
    """Best-effort terminate leftover serving processes, then wait for the NVIDIA GPU to look free."""
    from app.services.training_gpu import signal_serving_processes, wait_gpu_released
    import signal as signalmod

    selected = normalize_vendor(vendor)
    terminate_serving_uid(model_uid, selected)
    if gpu_idx is None or selected == "ascend":
        return True
    try:
        if wait_gpu_released(gpu_idx, timeout=8):
            return True
        signal_serving_processes(gpu_idx, signalmod.SIGTERM)
        if wait_gpu_released(gpu_idx, timeout=8):
            return True
        signal_serving_processes(gpu_idx, signalmod.SIGKILL)
        return wait_gpu_released(gpu_idx, timeout=5)
    except Exception:
        return False


def _reraise_failed_deploy(model_config: dict[str, Any], exc: BaseException, vendor: str | None = None) -> None:
    uid = str(model_config.get("model_uid") or "")
    gpu_idx = model_config.get("gpu_idx")
    released = cleanup_failed_serving(uid, gpu_idx if gpu_idx is not None else None, vendor)
    if isinstance(exc, subprocess.TimeoutExpired):
        detail = "部署超时"
    else:
        stderr = getattr(exc, "stderr", None) or getattr(exc, "stdout", None) or ""
        detail = format_deploy_error(stderr or str(exc))
    if released:
        detail = f"{detail}；已停止残留进程并释放设备"
    else:
        detail = f"{detail}；已尝试停止残留进程，但设备 {gpu_idx} 仍被占用"
    raise RuntimeError(detail) from exc


def deploy_model_via_runner(model_config: dict[str, Any], vendor="nvidia") -> dict[str, Any]:
    selected = normalize_vendor(vendor)
    apply_ascend_vllm_args(model_config, selected)
    index = int(model_config.get("gpu_idx") or 0)
    launch = dict(model_config)
    if selected == "ascend" or settings.TRAINING_BACKEND == "tinyllava":
        from app.services.training_gpu import (
            GpuBusyError, GpuReservedError, ascend_runtime_indexes, assert_gpu_runtime_free, gpu_lease,
        )
        from fastapi import HTTPException

        try:
            with gpu_lease(index, selected):
                if selected == "ascend":
                    launch["gpu_idx"] = ascend_runtime_indexes([index])[0]
                else:
                    assert_gpu_runtime_free(index)
                return _deploy_model_via_runner(launch, selected)
        except (GpuReservedError, GpuBusyError) as exc:
            raise HTTPException(409, str(exc)) from exc
    return _deploy_model_via_runner(launch, selected)


def _deploy_model_via_runner(model_config: dict[str, Any], vendor: str | None = None) -> dict[str, Any]:
    selected = normalize_vendor(vendor)
    server = _server_section(selected)
    temp = {"server": server, "models": [dict(model_config, enabled=True)]}
    python = _require_python(selected)
    startup = int(server.get("startup_timeout_seconds") or 90)
    load_timeout = int(server.get("model_load_timeout_seconds") or 300)
    uid = str(model_config.get("model_uid") or "")
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as f:
        json.dump(temp, f, ensure_ascii=False, indent=2)
        temp_path = f.name
    try:
        script = _runner_script()
        if uid.startswith("tinyllava-qwen2-task-"):
            _run_runner(
                [python, script, "--config", temp_path, "--skip-launch", "--skip-register"],
                selected,
                startup + 60,
            )
            serving = Path(__file__).resolve().parents[3] / "training" / "tinyllava" / "deploy_serving.py"
            cmd = [python, str(serving), "--config", temp_path,
                   "--runtime-root", str(Path(settings.TRAINING_RUNS_ROOT) / "serving-cache"),
                   "--serving-user", settings.TRAINING_SERVING_USER]
        else:
            cmd = [python, script, "--config", temp_path]
        proc = _run_runner(cmd, selected, startup + load_timeout + 120)
        return {"stdout": proc.stdout, "stderr": proc.stderr, "endpoint": xinference_endpoint(selected)}
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        if uid and serving_uid_is_loaded(uid, selected):
            return {
                "stdout": getattr(exc, "stdout", "") or "",
                "stderr": getattr(exc, "stderr", "") or "",
                "endpoint": xinference_endpoint(selected),
                "recovered": True,
            }
        _reraise_failed_deploy(model_config, exc, selected)
        raise
    finally:
        try:
            os.unlink(temp_path)
        except OSError:
            pass


def undeploy_model_via_runner(model_uid: str, vendor: str | None = None) -> dict[str, Any]:
    selected = normalize_vendor(vendor)
    server = _server_section(selected)
    temp = {"server": server, "models": [{"enabled": True, "model_uid": model_uid}]}
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as f:
        json.dump(temp, f, ensure_ascii=False, indent=2)
        temp_path = f.name
    try:
        python = _require_python(selected)
        proc = _run_runner(
            [python, _runner_script(), "--config", temp_path, "--terminate-models"],
            selected,
            120,
        )
        return {"stdout": proc.stdout, "stderr": proc.stderr}
    finally:
        try:
            os.unlink(temp_path)
        except OSError:
            pass


async def discover_local_node() -> list[dict[str, Any]]:
    from app.services.device_info import get_local_device_groups

    host = socket.gethostname()
    nodes = []
    for info in await get_local_device_groups():
        if not info["available"]:
            continue
        gpus = info["gpus"]
        vendor = info["vendor"]
        total = gpus[0].get("memory_total_mb")
        endpoint = xinference_endpoint(vendor)
        parsed = urlparse(endpoint)
        nodes.append({
            "name": f"{host}-{'gpu' if vendor == 'nvidia' else 'npu'}-node",
            "host": host,
            "port": parsed.port or (10004 if vendor == "ascend" else 10003),
            "vendor": vendor,
            "device_count": len(gpus),
            "labels": sorted({gpu["name"] for gpu in gpus if gpu.get("name")}),
            "status": "online",
            "capacity": {
                "vram_per_device_gb": round(total / 1024, 1) if total else None,
                "xinference_endpoint": endpoint,
            },
        })
    return nodes
