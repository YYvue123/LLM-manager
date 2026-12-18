"""微调模型管理 API"""
import json
import os
import subprocess
import asyncio
import tempfile
import zipfile
import httpx
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, asc, desc

from ipaddress import ip_address, ip_network

from app.config import settings
from app.database import get_db
from app.models import FinetunedModel, Task, User, Dataset, ModelEvaluation, ComputeNode, PromptTemplate, BaseModel as BaseModelRecord
from app.api.deps import get_current_user, require_permission
from app.services.rbac import get_user_data_scope, get_user_permissions
from app.services.audit import log_audit, get_client_ip
from app.services.inference_keys import get_or_create_active_key
from app.services.real_model_env import chat_completion, get_loaded_models, infer_deploy_config_for_path, scan_real_finetuned_models, undeploy_model_via_runner, deploy_model_via_runner, xinference_endpoint, inference_proxy_advertise_endpoint, format_deploy_error, repo_path
from app.utils.download_ticket import create_download_ticket, verify_download_ticket

router = APIRouter()


def _parse_json_list(s: str | None) -> list:
    if not s:
        return []
    try:
        out = json.loads(s)
        return out if isinstance(out, list) else []
    except Exception:
        return []


def _parse_json_obj(s: str | None) -> dict:
    if not s:
        return {}
    try:
        out = json.loads(s)
        return out if isinstance(out, dict) else {}
    except Exception:
        return {}


_PRIVATE_NETS = (
    ip_network("10.0.0.0/8"),
    ip_network("172.16.0.0/12"),
    ip_network("192.168.0.0/16"),
    ip_network("127.0.0.0/8"),
)


def _is_lan_host(hostname: str) -> bool:
    host = (hostname or "").split("%", 1)[0]
    if host in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        addr = ip_address(host)
        return any(addr in net for net in _PRIVATE_NETS)
    except ValueError:
        return False


def _public_inference_endpoint(request: Request, deployed: bool) -> str:
    """Use the forwarded site origin so model links survive domain and port changes."""
    if not deployed:
        return ""
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",", 1)[0].strip()
    proto = proto if proto in {"http", "https"} else request.url.scheme
    host = request.headers.get("x-forwarded-host", request.headers.get("host", "")).split(",", 1)[0].strip()
    forwarded_port = request.headers.get("x-forwarded-port", "").split(",", 1)[0].strip()
    if host and ":" not in host and forwarded_port and forwarded_port not in {"80", "443"}:
        host = f"{host}:{forwarded_port}"
    return f"{proto}://{host}/inference/v1/chat/completions" if host else ""


def _internal_inference_endpoint(request: Request | None = None, deployed: bool = True) -> str:
    if not deployed:
        return ""
    configured = (settings.HXPROJECT_INFERENCE_PROXY_ENDPOINT or "").strip()
    if configured:
        return f"{configured.rstrip('/')}/inference/v1/chat/completions"
    if request is not None:
        host = request.headers.get("host", "").split(",", 1)[0].strip()
        hostname = host.split(":")[0] if host else ""
        if host and _is_lan_host(hostname):
            proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",", 1)[0].strip()
            proto = proto if proto in {"http", "https"} else request.url.scheme
            return f"{proto}://{host}/inference/v1/chat/completions"
    return f"{inference_proxy_advertise_endpoint()}/inference/v1/chat/completions"


def _build_inference_call(endpoint: str, api_key: str, serving_name: str) -> dict:
    model = (serving_name or "").strip()
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": "你好"}]}, ensure_ascii=False)
    curl = ""
    if endpoint and api_key and model:
        escaped = body.replace("'", "'\"'\"'")
        curl = (
            f"curl -X POST '{endpoint}' \\\n"
            f"  -H 'Authorization: Bearer {api_key}' \\\n"
            f"  -H 'Content-Type: application/json' \\\n"
            f"  -d '{escaped}'"
        )
    return {
        "endpoint": endpoint or "",
        "authorization": f"Bearer {api_key}" if api_key else "",
        "model": model,
        "content_type": "application/json",
        "curl": curl,
    }


async def _user_inference_key(db: AsyncSession, current: User, can_share: bool) -> str:
    if not can_share:
        return ""
    _, raw = await get_or_create_active_key(db, current.id)
    return raw


async def _ensure_base_models_are_deployable(db: AsyncSession) -> None:
    bases = (await db.execute(select(BaseModelRecord))).scalars().all()
    existing = (await db.execute(select(FinetunedModel.parent_base_id).where(FinetunedModel.task_id.is_(None)))).scalars().all()
    existing_ids = {item for item in existing if item is not None}
    added = False
    for base in bases:
        if base.id in existing_ids:
            continue
        db.add(FinetunedModel(
            name=base.name, parent_base_id=base.id, root_base_name=base.name,
            version=base.version, size_gb=base.size_gb, path=base.source_path,
            lineage=base.name, vram_gb=base.vram_gb,
            quantization_type=base.quantization_type, hardware_type=base.hardware_type,
            capability_tags=base.capability_tags, scenario_tags=base.scenario_tags,
            serving_name=getattr(base, "serving_name", "") or "",
            deploy_config_json=getattr(base, "deploy_config_json", "{}") or "{}",
            created_by=base.created_by,
        ))
        added = True
    if added:
        await db.commit()


def resolve_deploy_vendor(model_hardware: str | None, node_vendor: str | None = None) -> str:
    """用户指定了算力节点时，按该节点上的真实加速卡部署。"""
    if node_vendor in {"ascend", "nvidia"}:
        return node_vendor
    return "ascend" if model_hardware == "ascend" else "nvidia"


def _round_size_gb(value) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _parse_int_list(s: str | None) -> list[int]:
    out = _parse_json_list(s)
    res = []
    for v in out:
        try:
            res.append(int(v))
        except (TypeError, ValueError):
            continue
    return res


async def _prompt_template_fields(db: AsyncSession, template_id: int | None) -> dict:
    if not template_id:
        return {
            "prompt_template_id": None,
            "prompt_template_name": "",
            "prompt_template_code": "",
            "system_prompt": "",
        }
    r = await db.execute(select(PromptTemplate).where(PromptTemplate.id == template_id))
    t = r.scalar_one_or_none()
    if not t:
        return {
            "prompt_template_id": template_id,
            "prompt_template_name": "",
            "prompt_template_code": "",
            "system_prompt": "",
        }
    return {
        "prompt_template_id": t.id,
        "prompt_template_name": t.name,
        "prompt_template_code": t.code,
        "system_prompt": t.system_prompt or "",
    }


def _parse_model_sort(sort_by: str, sort_order: str):
    col_map = {"created_at": FinetunedModel.created_at, "name": FinetunedModel.name, "version": FinetunedModel.version, "size_gb": FinetunedModel.size_gb, "deployed": FinetunedModel.deployed, "root_base_name": FinetunedModel.root_base_name}
    col = col_map.get(sort_by, FinetunedModel.created_at)
    return desc(col) if sort_order.lower() == "desc" else asc(col)


@router.get("")
async def list_models(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=500),
    search: str = Query(""),
    deployed: str = Query("", description="部署状态: true, false"),
    created_by: int = Query(None, description="创建人 user_id"),
    created_at_start: str = Query("", description="创建时间起 YYYY-MM-DD"),
    created_at_end: str = Query("", description="创建时间止 YYYY-MM-DD"),
    sort_by: str = Query("created_at", description="created_at, name, version, size_gb, deployed, root_base_name"),
    sort_order: str = Query("desc", description="asc, desc"),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:list")),
):
    await _ensure_base_models_are_deployable(db)
    can_share_inference_key = "model:inference" in await get_user_permissions(db, current)
    user_key = await _user_inference_key(db, current, can_share_inference_key)
    q = select(FinetunedModel)
    scope = await get_user_data_scope(db, current)
    if scope == "own":
        q = q.where(FinetunedModel.created_by == current.id)
    if search:
        q = q.where(
            or_(
                FinetunedModel.name.contains(search),
                FinetunedModel.root_base_name.contains(search),
                FinetunedModel.lineage.contains(search),
            )
        )
    if deployed == "true":
        q = q.where(FinetunedModel.deployed == True)
    elif deployed == "false":
        q = q.where(FinetunedModel.deployed == False)
    if created_by is not None:
        q = q.where(FinetunedModel.created_by == created_by)
    if created_at_start:
        q = q.where(FinetunedModel.created_at >= created_at_start)
    if created_at_end:
        end_val = created_at_end + " 23:59:59" if " " not in created_at_end else created_at_end
        q = q.where(FinetunedModel.created_at <= end_val)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.offset((page - 1) * page_size).limit(page_size).order_by(_parse_model_sort(sort_by, sort_order))
    result = await db.execute(q)
    items = result.scalars().all()
    creator_ids = {getattr(m, "created_by", None) for m in items if getattr(m, "created_by", None)}
    creator_map = {}
    if creator_ids:
        ur = await db.execute(select(User.id, User.username).where(User.id.in_(creator_ids)))
        creator_map = {r[0]: r[1] for r in ur.all()}
    task_ids = [m.task_id for m in items if m.task_id]
    task_dataset_map = {}
    task_name_map: dict[int, str] = {}
    if task_ids:
        tr = await db.execute(select(Task.id, Task.name, Task.dataset_id, Task.val_dataset_id).where(Task.id.in_(task_ids)))
        task_rows = {r[0]: (r[1], r[2], r[3]) for r in tr.all()}
        all_ds_ids = set()
        for tid, (tname, did, vid) in task_rows.items():
            task_name_map[tid] = tname or ""
            if did:
                all_ds_ids.add(did)
            if vid:
                all_ds_ids.add(vid)
        ds_map = {}
        if all_ds_ids:
            dsr = await db.execute(select(Dataset.id, Dataset.name).where(Dataset.id.in_(all_ds_ids)))
            ds_map = {r[0]: r[1] for r in dsr.all()}
        for tid, (tname, did, vid) in task_rows.items():
            task_dataset_map[tid] = (ds_map.get(did, "-") if did else "-", ds_map.get(vid, "-") if vid else "-")
    node_ids = {getattr(m, "deployed_node_id", None) for m in items if getattr(m, "deployed_node_id", None)}
    node_map = {}
    if node_ids:
        nr = await db.execute(select(ComputeNode.id, ComputeNode.name).where(ComputeNode.id.in_(node_ids)))
        node_map = {r[0]: r[1] for r in nr.all()}
    pt_ids = {getattr(m, "prompt_template_id", None) for m in items if getattr(m, "prompt_template_id", None)}
    pt_map = {}
    if pt_ids:
        ptr = await db.execute(select(PromptTemplate.id, PromptTemplate.name).where(PromptTemplate.id.in_(pt_ids)))
        pt_map = {r[0]: r[1] for r in ptr.all()}
    return {
        "items": [
            {
                "id": m.id, "name": m.name, "root_base_name": m.root_base_name,
                "version": m.version, "size_gb": _round_size_gb(m.size_gb), "lineage": m.lineage,
                "deployed": bool(m.deployed),
                "endpoint": m.endpoint,
                "internal_endpoint": _internal_inference_endpoint(request, bool(m.deployed)),
                "public_endpoint": _public_inference_endpoint(request, bool(m.deployed)),
                "inference_api_key": user_key if m.deployed else "",
                "internal_call": _build_inference_call(
                    _internal_inference_endpoint(request, bool(m.deployed)),
                    user_key if m.deployed else "",
                    getattr(m, "serving_name", "") or "",
                ) if m.deployed else {},
                "public_call": _build_inference_call(
                    _public_inference_endpoint(request, bool(m.deployed)),
                    user_key if m.deployed else "",
                    getattr(m, "serving_name", "") or "",
                ) if m.deployed else {},
                "deployed_node_id": getattr(m, "deployed_node_id", None),
                "deployed_node_name": node_map.get(getattr(m, "deployed_node_id", None), "") or "",
                "deployed_gpu_indexes": _parse_int_list(getattr(m, "deployed_gpu_indexes", None)),
                "vram_gb": getattr(m, "vram_gb", None),
                "quantization_type": getattr(m, "quantization_type", "") or "",
                "hardware_type": getattr(m, "hardware_type", "nvidia") or "nvidia",
                "capability_tags": _parse_json_list(getattr(m, "capability_tags", None)),
                "scenario_tags": _parse_json_list(getattr(m, "scenario_tags", None)),
                "prompt_template_id": getattr(m, "prompt_template_id", None),
                "prompt_template_name": pt_map.get(getattr(m, "prompt_template_id", None), "") or "",
                "serving_name": getattr(m, "serving_name", "") or "",
                "dataset_name": task_dataset_map.get(m.task_id, ("-", "-"))[0] if m.task_id else "-",
                "val_dataset_name": task_dataset_map.get(m.task_id, ("-", "-"))[1] if m.task_id else "-",
                "task_id": m.task_id,
                "task_name": task_name_map.get(m.task_id, "") if m.task_id else "",
                "last_inference_at": m.last_inference_at.isoformat() if getattr(m, "last_inference_at", None) else None,
                "last_inference_prompt": getattr(m, "last_inference_prompt", "") or "",
                "last_inference_result": getattr(m, "last_inference_result", "") or "",
                "created_at": m.created_at.isoformat(),
                "created_by": getattr(m, "created_by", None),
                "created_by_username": creator_map.get(getattr(m, "created_by", None), "-"),
            }
            for m in items
        ],
        "total": total or 0,
    }


@router.get("/options")
async def list_all_models(
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:list")),
):
    """获取全部微调模型（用于下拉选择，继续微调用）"""
    q = select(FinetunedModel)
    scope = await get_user_data_scope(db, current)
    if scope == "own":
        q = q.where(FinetunedModel.created_by == current.id)
    q = q.order_by(FinetunedModel.created_at.desc())
    result = await db.execute(q)
    items = result.scalars().all()
    return [
        {
            "id": m.id,
            "name": m.name,
            "version": m.version,
            "lineage": m.lineage,
            "size_gb": _round_size_gb(m.size_gb),
            "deployed": bool(m.deployed),
            "hardware_type": m.hardware_type or "nvidia",
        }
        for m in items
    ]


@router.post("/sync-real")
async def sync_real_models(
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:edit")),
):
    synced = 0
    for item in scan_real_finetuned_models():
        result = await db.execute(select(FinetunedModel).where(FinetunedModel.path == item["path"]))
        model = result.scalar_one_or_none()
        if not model:
            model = FinetunedModel(
                name=item["name"],
                root_base_name=item["root_base_name"],
                version=item["version"],
                size_gb=item["size_gb"],
                path=item["path"],
                lineage=item["lineage"],
                vram_gb=item["vram_gb"],
                quantization_type=item["quantization_type"],
                hardware_type=item["hardware_type"],
                serving_name=item["serving_name"],
                deploy_config_json=json.dumps(item["deploy_config"]),
                created_by=current.id,
            )
            db.add(model)
        else:
            model.name = item["name"]
            model.root_base_name = item["root_base_name"]
            model.version = item["version"]
            model.size_gb = item["size_gb"]
            model.lineage = item["lineage"]
            model.vram_gb = item["vram_gb"]
            model.quantization_type = item["quantization_type"]
            if not model.deployed:
                model.serving_name = item["serving_name"]
                model.deploy_config_json = json.dumps(item["deploy_config"])
        synced += 1
    base_models = await db.execute(select(BaseModelRecord))
    for base in base_models.scalars().all():
        result = await db.execute(
            select(FinetunedModel).where(FinetunedModel.parent_base_id == base.id, FinetunedModel.task_id.is_(None))
        )
        model = result.scalar_one_or_none()
        if not model:
            model = FinetunedModel(
                name=base.name,
                parent_base_id=base.id,
                root_base_name=base.name,
                version=base.version,
                size_gb=base.size_gb,
                path=base.source_path,
                lineage=base.name,
                vram_gb=base.vram_gb,
                quantization_type=base.quantization_type,
                hardware_type=base.hardware_type,
                capability_tags=base.capability_tags,
                scenario_tags=base.scenario_tags,
                serving_name=getattr(base, "serving_name", "") or "",
                deploy_config_json=getattr(base, "deploy_config_json", "{}") or "{}",
                created_by=current.id,
            )
            db.add(model)
        else:
            model.name = base.name
            model.root_base_name = base.name
            model.version = base.version
            model.size_gb = base.size_gb
            model.path = base.source_path
            model.lineage = base.name
            model.vram_gb = base.vram_gb
            model.quantization_type = base.quantization_type
            model.hardware_type = base.hardware_type
            model.capability_tags = base.capability_tags
            model.scenario_tags = base.scenario_tags
            if not model.deployed:
                model.serving_name = getattr(base, "serving_name", "") or ""
                model.deploy_config_json = getattr(base, "deploy_config_json", "{}") or "{}"
        synced += 1
    try:
        loaded = await get_loaded_models()
        loaded_ids = {item.get("id") for item in loaded.get("data", []) if item.get("id")}
        r = await db.execute(select(FinetunedModel))
        for model in r.scalars().all():
            model.deployed = 1 if (getattr(model, "serving_name", "") or "") in loaded_ids else 0
            if model.deployed and not model.endpoint:
                model.endpoint = xinference_endpoint()
            if not model.deployed:
                model.endpoint = ""
    except Exception:
        pass
    await db.commit()
    return {"message": "同步完成", "synced": synced}


@router.get("/{model_id}")
async def get_model(
    model_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:view")),
):
    can_share_inference_key = "model:inference" in await get_user_permissions(db, current)
    user_key = await _user_inference_key(db, current, can_share_inference_key)
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(404, "微调模型不存在")
    loss_history = []
    mlflow_metrics = {}
    checkpoint_steps = []
    best_checkpoint_step = None
    early_stopped_at_step = None
    if m.task_id:
        tr = await db.execute(select(Task).where(Task.id == m.task_id))
        t = tr.scalar_one_or_none()
        if t and t.loss_history:
            try:
                loss_history = json.loads(t.loss_history)
            except Exception:
                pass
        if getattr(m, "mlflow_metrics", None):
            try:
                mlflow_metrics = json.loads(m.mlflow_metrics)
            except Exception:
                pass
        elif t and getattr(t, "mlflow_metrics", None):
            try:
                mlflow_metrics = json.loads(t.mlflow_metrics)
            except Exception:
                pass
        if t:
            try:
                checkpoint_steps = json.loads(getattr(t, "checkpoint_steps", None) or "[]")
            except Exception:
                pass
            best_checkpoint_step = getattr(t, "best_checkpoint_step", None)
            early_stopped_at_step = getattr(t, "early_stopped_at_step", None)
    creator_name = "-"
    if getattr(m, "created_by", None):
        ur = await db.execute(select(User.username).where(User.id == m.created_by))
        u = ur.scalar_one_or_none()
        if u:
            creator_name = u
    training_config = {}
    try:
        training_config = json.loads(getattr(m, "training_config", None) or "{}")
    except Exception:
        pass
    dataset_name, val_dataset_name = "-", "-"
    task_name = ""
    if m.task_id:
        tr = await db.execute(select(Task.name, Task.dataset_id, Task.val_dataset_id).where(Task.id == m.task_id))
        task_row = tr.first()
        if task_row:
            task_name = task_row[0] or ""
            if task_row[1]:
                dr = await db.execute(select(Dataset.name).where(Dataset.id == task_row[1]))
                dn = dr.scalars().first()
                dataset_name = dn if dn else "-"
            if task_row[2]:
                vr = await db.execute(select(Dataset.name).where(Dataset.id == task_row[2]))
                vn = vr.scalars().first()
                val_dataset_name = vn if vn else "-"
    deployed_node_name = ""
    if getattr(m, "deployed_node_id", None):
        nr = await db.execute(select(ComputeNode.name).where(ComputeNode.id == m.deployed_node_id))
        nn = nr.scalar_one_or_none()
        deployed_node_name = nn or ""
    pt_fields = await _prompt_template_fields(db, getattr(m, "prompt_template_id", None))
    return {
        "id": m.id, "name": m.name, "root_base_name": m.root_base_name,
        "version": m.version, "size_gb": _round_size_gb(m.size_gb), "lineage": m.lineage,
        "deployed": bool(m.deployed),
        "endpoint": m.endpoint,
        "internal_endpoint": _internal_inference_endpoint(request, bool(m.deployed)),
        "public_endpoint": _public_inference_endpoint(request, bool(m.deployed)),
        "inference_api_key": user_key if m.deployed else "",
        "internal_call": _build_inference_call(
            _internal_inference_endpoint(request, bool(m.deployed)),
            user_key if m.deployed else "",
            getattr(m, "serving_name", "") or "",
        ) if m.deployed else {},
        "public_call": _build_inference_call(
            _public_inference_endpoint(request, bool(m.deployed)),
            user_key if m.deployed else "",
            getattr(m, "serving_name", "") or "",
        ) if m.deployed else {},
        "deployed_node_id": getattr(m, "deployed_node_id", None),
        "deployed_node_name": deployed_node_name,
        "deployed_gpu_indexes": _parse_int_list(getattr(m, "deployed_gpu_indexes", None)),
        "vram_gb": getattr(m, "vram_gb", None),
        "path": m.path,
        "quantization_type": getattr(m, "quantization_type", "") or "",
        "hardware_type": getattr(m, "hardware_type", "nvidia") or "nvidia",
        "capability_tags": _parse_json_list(getattr(m, "capability_tags", None)),
        "scenario_tags": _parse_json_list(getattr(m, "scenario_tags", None)),
        "serving_name": getattr(m, "serving_name", "") or "",
        "deploy_config": _parse_json_obj(getattr(m, "deploy_config_json", None)),
        **pt_fields,
        "parent_base_id": m.parent_base_id, "parent_model_id": m.parent_model_id,
        "task_id": m.task_id, "task_name": task_name,
        "dataset_name": dataset_name, "val_dataset_name": val_dataset_name,
        "last_inference_at": m.last_inference_at.isoformat() if getattr(m, "last_inference_at", None) else None,
        "last_inference_prompt": getattr(m, "last_inference_prompt", "") or "",
        "last_inference_result": getattr(m, "last_inference_result", "") or "",
        "loss_history": loss_history,
        "mlflow_metrics": mlflow_metrics,
        "training_config": training_config,
        "checkpoint_steps": checkpoint_steps,
        "best_checkpoint_step": best_checkpoint_step,
        "early_stopped_at_step": early_stopped_at_step,
        "created_at": m.created_at.isoformat(),
        "created_by": getattr(m, "created_by", None),
        "created_by_username": creator_name,
    }


def _get_model_dir(m) -> str | None:
    """获取模型文件目录的绝对路径，不存在返回 None"""
    candidates: list[Path] = []
    if m.path:
        raw = Path(m.path).expanduser()
        if raw.is_absolute():
            candidates.append(raw)
        else:
            # 模拟训练产物位于 MODELS_DIR；真实模型配置中的相对路径则相对 TinyLLaVA 仓库。
            candidates.extend((
                Path(settings.MODELS_DIR) / raw,
                repo_path(raw),
                Path(settings.MODELS_DIR) / raw.name,  # 兼容旧数据
            ))
    if m.task_id:
        candidates.append(Path(settings.MODELS_DIR) / f"task_{m.task_id}")
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
            if resolved.is_dir():
                return str(resolved)
        except OSError:
            continue
    return None


_MODEL_FILE_SUFFIXES = {
    ".bin", ".json", ".md", ".model", ".pt", ".pth", ".safetensors",
    ".tiktoken", ".txt", ".jinja",
}
_MODEL_FILE_NAMES = {"merges.txt", "vocab.json", "tokenizer.model"}


def _is_downloadable_model_file(path: Path) -> bool:
    """仅开放模型权重、配置及 tokenizer 文件，不暴露日志或隐藏文件。"""
    return (
        not any(part.startswith(".") for part in path.parts)
        and (path.suffix.lower() in _MODEL_FILE_SUFFIXES or path.name in _MODEL_FILE_NAMES)
    )


def _list_downloadable_model_files(model_dir: str) -> list[dict]:
    root = Path(model_dir)
    files = []
    try:
        for path in sorted(root.rglob("*")):
            relative = path.relative_to(root)
            if _is_downloadable_model_file(relative) and path.is_file() and not path.is_symlink():
                files.append({"name": relative.as_posix(), "size": path.stat().st_size})
    except OSError:
        return []
    return files


def _resolve_downloadable_model_file(model_dir: str, filename: str) -> Path | None:
    root = Path(model_dir).resolve()
    candidate = root / filename
    if candidate.is_symlink():
        return None
    try:
        requested = candidate.resolve()
        requested.relative_to(root)
    except (OSError, ValueError):
        return None
    relative = requested.relative_to(root)
    if not _is_downloadable_model_file(relative) or not requested.is_file() or requested.is_symlink():
        return None
    return requested


@router.post("/{model_id}/download-ticket")
async def create_model_download_ticket(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:download")),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    model = result.scalar_one_or_none()
    if not model:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(model, "created_by", None) != current.id:
        raise HTTPException(404, "微调模型不存在")
    if not _get_model_dir(model):
        raise HTTPException(404, "模型文件目录不存在")
    ticket = create_download_ticket(current.username, "model_archive", model_id=model_id)
    return {"ticket": ticket}


@router.get("/{model_id}/download-browser")
async def download_model_archive_in_browser(
    model_id: int,
    ticket: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    username = verify_download_ticket(ticket, "model_archive", model_id=model_id)
    if not username:
        raise HTTPException(401, "下载链接无效或已过期")
    current = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if not current:
        raise HTTPException(401, "下载用户不存在")
    return await download_model_file(model_id, None, db, current)


@router.get("/{model_id}/files")
async def list_model_files(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:download")),
):
    """列出模型目录下的可下载文件"""
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(404, "微调模型不存在")
    model_dir = _get_model_dir(m)
    if not model_dir:
        return {"files": []}
    return {"files": _list_downloadable_model_files(model_dir)}


@router.get("/{model_id}/download")
async def download_model_file(
    model_id: int,
    file: str | None = Query(None, description="可选文件名；不传时下载完整模型 ZIP"),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:download")),
):
    """下载模型目录下的指定文件"""
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(404, "微调模型不存在")
    model_dir = _get_model_dir(m)
    if not model_dir:
        raise HTTPException(404, "模型文件目录不存在")
    if file is None:
        files = _list_downloadable_model_files(model_dir)
        if not files:
            raise HTTPException(404, "没有可下载的模型文件")
        handle, archive = tempfile.mkstemp(suffix=".zip")
        os.close(handle)
        root = Path(model_dir)

        def pack():
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as zf:
                for item in files:
                    path = _resolve_downloadable_model_file(model_dir, item["name"])
                    if path:
                        zf.write(path, Path("model") / path.relative_to(root))

        try:
            await asyncio.to_thread(pack)
        except Exception:
            if os.path.exists(archive):
                os.unlink(archive)
            raise
        archive_name = f"{m.name}-{m.version}.zip".replace(" ", "-")
        return FileResponse(
            archive,
            filename=archive_name,
            background=BackgroundTask(os.unlink, archive),
        )
    fp = _resolve_downloadable_model_file(model_dir, file)
    if not fp:
        raise HTTPException(404, f"文件 {file} 不存在")
    download_name = f"{m.name}-{m.version}-{fp.name}".replace(" ", "-")
    return FileResponse(str(fp), filename=download_name)


class ChatRequest(BaseModel):
    prompt: str = Field(max_length=16000)
    image_data_url: str | None = Field(default=None, max_length=7*1024*1024)


class DeployRequest(BaseModel):
    """部署时可选指定算力节点、占用 GPU 与提示词模板"""
    node_id: int | None = None
    gpu_memory_utilization: float | None = Field(default=None, gt=0, le=1)
    gpu_indexes: list[int] | None = None  # 部署占用的具体 GPU index 列表
    prompt_template_id: int | None = None


class ModelMetadataUpdate(BaseModel):
    """更新调度元数据与提示词模板"""
    vram_gb: float | None = None
    quantization_type: str | None = None
    hardware_type: str | None = None
    capability_tags: list[str] | None = None
    scenario_tags: list[str] | None = None
    prompt_template_id: int | None = None


@router.patch("/{model_id}/metadata")
async def update_model_metadata(
    model_id: int,
    data: ModelMetadataUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:edit")),
):
    """更新微调模型的能力/场景标签与显存等元数据（用于调度）"""
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    if data.vram_gb is not None:
        m.vram_gb = data.vram_gb
    if data.quantization_type is not None:
        m.quantization_type = data.quantization_type
    if data.hardware_type is not None:
        m.hardware_type = data.hardware_type
    if data.capability_tags is not None:
        m.capability_tags = json.dumps(data.capability_tags)
    if data.scenario_tags is not None:
        m.scenario_tags = json.dumps(data.scenario_tags)
    if "prompt_template_id" in data.model_fields_set:
        if data.prompt_template_id:
            tr = await db.execute(select(PromptTemplate).where(PromptTemplate.id == data.prompt_template_id, PromptTemplate.is_active == 1))
            if not tr.scalar_one_or_none():
                raise HTTPException(400, "提示词模板不存在或未启用")
        m.prompt_template_id = data.prompt_template_id
    await db.commit()
    await log_audit(db, "model", "update_metadata", user_id=current.id, username=getattr(current, "username", ""), target_id=model_id, detail=m.name, ip=get_client_ip(request))
    await db.commit()
    return {"message": "元数据已更新"}


@router.post("/{model_id}/chat")
async def chat_inference(
    model_id: int,
    body: ChatRequest,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:inference")),
):
    """在线推理：调用真实 Xinference OpenAI 兼容接口"""
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(404, "微调模型不存在")
    prompt = (body.prompt or "").strip()
    if not prompt:
        raise HTTPException(400, "请输入 prompt")
    if not m.deployed:
        raise HTTPException(400, "模型未部署，请先部署后再进行推理测试")
    from app.services.inference_image import validate_image_data_url
    try:
        image_data_url = validate_image_data_url(body.image_data_url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    routed_node_id = None
    routed_node_name = None
    if getattr(m, "deployed_node_id", None):
        nr = await db.execute(select(ComputeNode).where(ComputeNode.id == m.deployed_node_id))
        node = nr.scalar_one_or_none()
        if not node or (node.status or "") != "online":
            raise HTTPException(503, "模型所在算力节点离线或不可用，请稍后重试或联系管理员")
        routed_node_id = node.id
        routed_node_name = node.name
    serving_name = getattr(m, "serving_name", "") or _parse_json_obj(getattr(m, "deploy_config_json", None)).get("model_uid") or m.name
    pt_fields = await _prompt_template_fields(db, getattr(m, "prompt_template_id", None))
    try:
        completion = await chat_completion(serving_name, prompt, pt_fields.get("system_prompt", ""), image_data_url=image_data_url, routing_user_id=current.id)
        content = completion["choices"][0]["message"]["content"]
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, f"真实推理调用失败: {exc}") from exc
    # 持久化最近一次推理，便于在列表/详情中展示
    m.last_inference_at = datetime.utcnow()
    m.last_inference_prompt = prompt[:2000]
    m.last_inference_result = str(content)[:4000]
    await db.commit()
    return {
        "content": content,
        "model": m.name,
        "prompt": prompt,
        "applied_prompt_template": pt_fields.get("prompt_template_name", ""),
        "routed_node_id": routed_node_id,
        "routed_node_name": routed_node_name,
        "last_inference_at": m.last_inference_at.isoformat(),
    }


@router.post("/{model_id}/deploy")
async def deploy_model(
    model_id: int,
    request: Request,
    body: DeployRequest | None = None,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:deploy")),
):
    """部署模型：调用真实 Xinference runner"""
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    if m.deployed:
        raise HTTPException(400, "模型已部署")
    from app.services.device_info import is_local_compute_host

    node_id = body.node_id if body else None
    prompt_template_id = body.prompt_template_id if body else None
    gpu_indexes = list(body.gpu_indexes) if body and body.gpu_indexes else []
    if prompt_template_id:
        tr = await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_template_id, PromptTemplate.is_active == 1))
        if not tr.scalar_one_or_none():
            raise HTTPException(400, "提示词模板不存在或未启用")
        m.prompt_template_id = prompt_template_id
    deployed_node_id = None
    node = None
    if node_id:
        nr = await db.execute(select(ComputeNode).where(ComputeNode.id == node_id, ComputeNode.status == "online"))
        node = nr.scalar_one_or_none()
        if not node:
            raise HTTPException(400, "所选算力节点不存在或非在线状态")
    elif gpu_indexes:
        raise HTTPException(400, "未指定算力节点时不可选择 GPU")
    vendor = resolve_deploy_vendor(m.hardware_type, node.vendor if node else None)
    worker = settings.ASCEND_XINFERENCE_WORKER if vendor == "ascend" else settings.NVIDIA_XINFERENCE_WORKER
    if vendor == "ascend" and not worker:
        raise HTTPException(503, "未配置昇腾 Xinference worker")
    if vendor == "nvidia" and settings.ASCEND_XINFERENCE_WORKER and not worker:
        raise HTTPException(503, "共享 Xinference supervisor 时请配置 NVIDIA worker，以固定部署厂商")
    if worker and settings.ASCEND_XINFERENCE_WORKER == settings.NVIDIA_XINFERENCE_WORKER:
        raise HTTPException(503, "昇腾和 NVIDIA 必须配置不同的 Xinference worker")
    if node:
        if (node.vendor or "nvidia") != vendor:
            raise HTTPException(400, "所选节点厂商与模型硬件类型不匹配")
        if worker and not is_local_compute_host(node.host):
            raise HTTPException(400, "请选择与执行 worker 对应的本机算力节点")
        deployed_node_id = node.id
        if gpu_indexes:
            valid_max = (node.device_count or 0) - 1
            for idx in gpu_indexes:
                if not isinstance(idx, int) or idx < 0 or (valid_max >= 0 and idx > valid_max):
                    raise HTTPException(400, f"GPU 索引 {idx} 越界，节点共 {node.device_count or 0} 卡")
        m.hardware_type = vendor
    else:
        node = (
            await db.execute(
                select(ComputeNode).where(
                    ComputeNode.host == settings.TRAINING_NODE_HOST,
                    ComputeNode.status == "online",
                    ComputeNode.vendor == vendor,
                ).limit(1)
            )
        ).scalar_one_or_none()
        if node is None:
            nodes = (await db.scalars(select(ComputeNode).where(
                ComputeNode.status == "online", ComputeNode.vendor == vendor,
            ).order_by(ComputeNode.id))).all()
            node = next((item for item in nodes if not worker or is_local_compute_host(item.host)), None)
        if node:
            deployed_node_id = node.id
    if worker and not node:
        raise HTTPException(409, "请先同步相应厂商的本机算力节点")
    if worker and len(gpu_indexes) > 1:
        raise HTTPException(400, "当前部署仅支持单卡")
    deploy_config = _parse_json_obj(getattr(m, "deploy_config_json", None))
    if m.task_id:
        from app.models import TrainingRun, TrainingExport
        real_run = await db.scalar(select(TrainingRun).where(TrainingRun.task_id == m.task_id).limit(1))
        if real_run:
            export = await db.scalar(select(TrainingExport).where(TrainingExport.model_id == m.id,
                                                                   TrainingExport.status == 'completed'))
            if not export:
                raise HTTPException(409, 'The training artifact has no verified serving export')
            from pathlib import Path
            artifact = json.loads((Path(export.output_path) / 'artifact.json').read_text())
            expected = artifact['deploy_config']
            runtime_keys = {'gpu_idx', 'gpu_memory_utilization', 'placement_vendor'}
            if {k:v for k,v in deploy_config.items() if k not in runtime_keys} != {k:v for k,v in expected.items() if k not in runtime_keys}:
                raise HTTPException(409, 'Serving configuration no longer matches the verified artifact')
    if not deploy_config:
        deploy_config = infer_deploy_config_for_path(m.path, fallback_name=m.name)
    if body and body.gpu_memory_utilization is not None:
        deploy_config['gpu_memory_utilization'] = body.gpu_memory_utilization
    preferred = None
    try:
        preferred = int(deploy_config.get("gpu_idx")) if deploy_config.get("gpu_idx") is not None else None
    except (TypeError, ValueError):
        preferred = None
    if node:
        from app.api.compute_nodes import _collect_node_usage, _summary_from_usage
        from app.services.gpu_occupancy import occupied_gpu_indexes, resolve_gpu_indexes
        usage = await _collect_node_usage(db, [node.id])
        used = set(_summary_from_usage(node.device_count or 0, usage.get(node.id, {})).get("gpu_used_indexes") or [])
        if gpu_indexes:
            busy = occupied_gpu_indexes(gpu_indexes, used)
            if busy:
                labels = ", ".join(f"GPU{i}" for i in busy)
                raise HTTPException(409, f"{labels} 已被占用，请先停止该卡上的模型或任务")
        else:
            gpu_indexes = resolve_gpu_indexes(
                [], count=1, device_count=node.device_count or 0, used=used,
                preferred=preferred if preferred is not None else 0,
            )
            if not gpu_indexes:
                raise HTTPException(409, "节点 GPU 均被占用，请先停止已部署模型或训练任务后再部署")
    if gpu_indexes:
        deploy_config["gpu_idx"] = gpu_indexes[0]
    elif preferred is not None:
        deploy_config["gpu_idx"] = preferred
        gpu_indexes = [preferred]
    else:
        deploy_config["gpu_idx"] = 0
        gpu_indexes = [0]
    try:
        import asyncio
        if worker:
            deploy_result = await asyncio.to_thread(deploy_model_via_runner, deploy_config, vendor)
            deploy_config["placement_vendor"] = vendor
        else:
            deploy_result = await asyncio.to_thread(deploy_model_via_runner, deploy_config)
            deploy_config.pop("placement_vendor", None)
    except HTTPException:
        raise
    except subprocess.CalledProcessError as exc:
        raise HTTPException(500, format_deploy_error(exc.stderr or exc.stdout or "")) from exc
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(500, "部署超时，已尝试停止残留进程") from exc
    except RuntimeError as exc:
        raise HTTPException(500, str(exc)) from exc
    m.deployed = 1
    m.endpoint = deploy_result["endpoint"]
    m.deployed_node_id = deployed_node_id
    m.deployed_gpu_indexes = json.dumps(sorted(set(int(i) for i in gpu_indexes))) if gpu_indexes else "[]"
    m.serving_name = str(deploy_config.get("model_uid") or m.serving_name or m.name)
    m.deploy_config_json = json.dumps(deploy_config)
    await db.commit()
    await log_audit(db, "model", "deploy", user_id=current.id, username=getattr(current, "username", ""), target_id=model_id, detail=m.name, ip=get_client_ip(request))
    await db.commit()
    user_key = await _user_inference_key(db, current, True)
    serving = str(m.serving_name or "")
    internal = _internal_inference_endpoint(request, True)
    public = _public_inference_endpoint(request, True)
    return {
        "endpoint": m.endpoint,
        "internal_endpoint": internal,
        "public_endpoint": public,
        "inference_api_key": user_key,
        "serving_name": serving,
        "internal_call": _build_inference_call(internal, user_key, serving),
        "public_call": _build_inference_call(public, user_key, serving),
        "deployed_node_id": deployed_node_id,
        "deployed_gpu_indexes": _parse_int_list(m.deployed_gpu_indexes),
    }


@router.post("/{model_id}/undeploy")
async def undeploy_model(
    model_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:undeploy")),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    serving_name = getattr(m, "serving_name", "") or _parse_json_obj(getattr(m, "deploy_config_json", None)).get("model_uid")
    placement = _parse_json_obj(m.deploy_config_json).get("placement_vendor")
    if serving_name:
        try:
            if placement:
                import asyncio
                from app.services.worker_serving import stop_worker_model
                from app.services.training_gpu import gpu_lease, wait_gpu_released

                indexes = _parse_int_list(m.deployed_gpu_indexes)
                if indexes:
                    with gpu_lease(indexes[0], placement):
                        await asyncio.to_thread(stop_worker_model, serving_name)
                        released = await asyncio.to_thread(wait_gpu_released, indexes[0], vendor=placement)
                        if not released:
                            raise RuntimeError("服务已停止，但设备释放状态暂无法确认")
                else:
                    await asyncio.to_thread(stop_worker_model, serving_name)
            else:
                undeploy_model_via_runner(serving_name)
        except subprocess.CalledProcessError as exc:
            raise HTTPException(500, exc.stderr or exc.stdout or "停止部署失败") from exc
        except (RuntimeError, httpx.HTTPError, OSError) as exc:
            raise HTTPException(502, str(exc)) from exc
    m.deployed = 0
    m.endpoint = ""
    m.deployed_node_id = None
    m.deployed_gpu_indexes = "[]"
    await db.commit()
    await log_audit(db, "model", "undeploy", user_id=current.id, username=getattr(current, "username", ""), target_id=model_id, detail=m.name, ip=get_client_ip(request))
    await db.commit()
    return {"message": "已停止部署"}


@router.get("/{model_id}/evaluations")
async def list_model_evaluations(
    model_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:view")),
):
    """列出该微调模型下的评估记录"""
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(404, "微调模型不存在")
    q = select(ModelEvaluation).where(ModelEvaluation.model_id == model_id).order_by(ModelEvaluation.created_at.desc())
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.offset((page - 1) * page_size).limit(page_size)
    r = await db.execute(q)
    items = r.scalars().all()
    return {
        "items": [
            {
                "id": e.id, "name": e.name, "status": e.status, "progress": e.progress,
                "dataset_id": e.dataset_id, "created_at": e.created_at.isoformat(),
            }
            for e in items
        ],
        "total": total or 0,
    }


@router.delete("/{model_id}")
async def delete_model(
    model_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:delete")),
):
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    if m.deployed:
        raise HTTPException(409, 'Undeploy the model before deleting its record')
    from app.models import TrainingExport
    export = await db.scalar(select(TrainingExport).where(TrainingExport.model_id == model_id))
    if export:
        export.model_id = None
        export.status = 'failed'
        export.failure_stage = 'model_record_deleted'
        export.error_message = f'Model record {model_id} was deleted; the training artifacts remain available for export'
        task = await db.get(Task, m.task_id)
        if task and task.created_model_id == model_id:
            task.created_model_id = None
    name = m.name
    await db.delete(m)
    await log_audit(db, "model", "delete", user_id=current.id, username=getattr(current, "username", ""), target_id=model_id, detail=name, ip=get_client_ip(request))
    await db.commit()
    return {"message": "删除成功"}
