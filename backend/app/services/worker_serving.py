"""Start and stop a model on an explicitly selected Xinference worker."""

from urllib.parse import quote

import httpx

from app.services.real_model_env import repo_path, xinference_endpoint


def _check(response):
    if response.is_error:
        raise RuntimeError(f"Xinference {response.status_code}: {response.text[:1000]}")


def stop_worker_model(uid):
    endpoint = xinference_endpoint()
    with httpx.Client(base_url=endpoint, timeout=60) as client:
        response = client.delete(f"/v1/models/{quote(uid, safe='')}")
        if response.status_code != 404:
            _check(response)


def launch_worker_model(config, worker, runtime_index):
    endpoint = xinference_endpoint()
    name = config.get("model_name")
    uid = config.get("model_uid")
    if not name or not uid:
        raise RuntimeError("部署配置缺少 model_name 或 model_uid")
    path = f"/v1/models/{quote(uid, safe='')}"
    with httpx.Client(base_url=endpoint, timeout=300) as client:
        existing = client.get("/v1/models")
        _check(existing)
        if any(model.get("id") == uid for model in existing.json()["data"]):
            raise RuntimeError(f"模型 {uid} 已在 Xinference 运行，请先停止现有实例")
        if config.get("register_file"):
            registration = client.get(f"/v1/model_registrations/LLM/{quote(name, safe='')}")
            if registration.status_code == 404:
                definition = repo_path(config["register_file"]).read_text(encoding="utf-8")
                _check(client.post("/v1/model_registrations/LLM", json={
                    "model": definition, "persist": True, "worker_ip": worker,
                }))
            else:
                _check(registration)
        payload = {
            "model_name": name, "model_uid": uid, "model_type": "LLM",
            "model_engine": "vLLM", "model_format": config.get("model_format") or "pytorch",
            "quantization": config.get("quantization") or "none",
            "worker_ip": worker, "replica": 1, "n_worker": 1, "n_gpu": 1, "gpu_idx": [runtime_index],
            "enable_virtual_env": False,
            "trust_remote_code": config.get("trust_remote_code", False),
        }
        for source, target in (
            ("size_in_billions", "model_size_in_billions"), ("context_length", "max_model_len"),
            ("gpu_memory_utilization", "gpu_memory_utilization"),
            ("limit_mm_per_prompt", "limit_mm_per_prompt"), ("enforce_eager", "enforce_eager"),
        ):
            if config.get(source) is not None:
                payload[target] = config[source]
        if config.get("source", "local") == "local" and config.get("model_path"):
            payload["model_path"] = str(repo_path(config["model_path"]))
        response = client.post("/v1/models", params={"wait_ready": "true"}, json=payload)
        _check(response)
        try:
            _check(client.get(path))
        except (httpx.HTTPError, RuntimeError):
            client.delete(path, timeout=60)
            raise
    return {"endpoint": endpoint}
