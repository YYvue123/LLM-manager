"""微调模型管理 API"""
import json
import os
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, asc, desc
import uuid

from app.config import settings
from app.database import get_db
from app.models import FinetunedModel, Task, User, Dataset, ModelEvaluation, ComputeNode, PromptTemplate
from app.api.deps import get_current_user, require_permission
from app.services.rbac import get_user_data_scope
from app.services.audit import log_audit, get_client_ip
from app.models import User

router = APIRouter()


def _parse_json_list(s: str | None) -> list:
    if not s:
        return []
    try:
        out = json.loads(s)
        return out if isinstance(out, list) else []
    except Exception:
        return []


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
                "version": m.version, "size_gb": m.size_gb, "lineage": m.lineage,
                "deployed": bool(m.deployed), "endpoint": m.endpoint,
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
    return [{"id": m.id, "name": m.name, "version": m.version, "lineage": m.lineage, "size_gb": m.size_gb} for m in items]


@router.get("/{model_id}")
async def get_model(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:view")),
):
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
        "version": m.version, "size_gb": m.size_gb, "lineage": m.lineage,
        "deployed": bool(m.deployed), "endpoint": m.endpoint,
        "deployed_node_id": getattr(m, "deployed_node_id", None),
        "deployed_node_name": deployed_node_name,
        "deployed_gpu_indexes": _parse_int_list(getattr(m, "deployed_gpu_indexes", None)),
        "vram_gb": getattr(m, "vram_gb", None),
        "path": m.path,
        "quantization_type": getattr(m, "quantization_type", "") or "",
        "hardware_type": getattr(m, "hardware_type", "nvidia") or "nvidia",
        "capability_tags": _parse_json_list(getattr(m, "capability_tags", None)),
        "scenario_tags": _parse_json_list(getattr(m, "scenario_tags", None)),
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
    if not m.path:
        if m.task_id:
            return os.path.abspath(os.path.join(settings.MODELS_DIR, f"task_{m.task_id}"))
        return None
    p = os.path.abspath(m.path) if os.path.isabs(m.path) else os.path.abspath(os.path.join(settings.MODELS_DIR, os.path.basename(m.path)))
    return p if os.path.isdir(p) else None


@router.get("/{model_id}/files")
async def list_model_files(
    model_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("model:view")),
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
    allowed = ("adapter_config.json", "adapter_model.safetensors", "README.md")
    files = []
    for f in allowed:
        fp = os.path.join(model_dir, f)
        if os.path.isfile(fp):
            files.append({"name": f, "size": os.path.getsize(fp)})
    return {"files": files}


@router.get("/{model_id}/download")
async def download_model_file(
    model_id: int,
    file: str = Query(..., description="文件名，如 adapter_config.json"),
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
    allowed = ("adapter_config.json", "adapter_model.safetensors", "README.md")
    if file not in allowed:
        raise HTTPException(400, f"仅支持下载: {', '.join(allowed)}")
    model_dir = _get_model_dir(m)
    if not model_dir:
        raise HTTPException(404, "模型文件目录不存在")
    fp = os.path.join(model_dir, file)
    if not os.path.isfile(fp):
        raise HTTPException(404, f"文件 {file} 不存在")
    return FileResponse(fp, filename=f"{m.name}-{m.version}-{file}".replace(" ", "-"))


class ChatRequest(BaseModel):
    prompt: str


class DeployRequest(BaseModel):
    """部署时可选指定算力节点、占用 GPU 与提示词模板"""
    node_id: int | None = None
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
    """在线推理：网关按部署节点路由，仅当节点在线时返回；响应带 routed_node_id 便于调试（当前仍 Mock 转发）"""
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
    routed_node_id = None
    routed_node_name = None
    if m.deployed and getattr(m, "deployed_node_id", None):
        nr = await db.execute(select(ComputeNode).where(ComputeNode.id == m.deployed_node_id))
        node = nr.scalar_one_or_none()
        if not node or (node.status or "") != "online":
            raise HTTPException(503, "模型所在算力节点离线或不可用，请稍后重试或联系管理员")
        routed_node_id = node.id
        routed_node_name = node.name
    elif m.deployed:
        # 已部署但未绑定节点：仍允许推理（兼容旧数据），路由信息为空
        pass
    # 未部署时也允许 Mock 推理（便于测试），routed_* 为空
    mock_content = f"[模拟回复] 针对您的问题「{prompt[:50]}{'...' if len(prompt) > 50 else ''}」，当前为 Mock 推理模式。接入真实推理服务后此处将返回模型的实际输出。"
    if routed_node_id:
        mock_content += f" [网关已路由至节点: {routed_node_name}]"
    # 持久化最近一次推理，便于在列表/详情中展示
    m.last_inference_at = datetime.utcnow()
    m.last_inference_prompt = prompt[:2000]
    m.last_inference_result = mock_content[:4000]
    await db.commit()
    return {
        "content": mock_content,
        "model": m.name,
        "prompt": prompt,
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
    """部署模型：可选指定算力节点，endpoint 按节点 host 生成（当前仍为占位，未真正启动推理进程）"""
    result = await db.execute(select(FinetunedModel).where(FinetunedModel.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(404, "微调模型不存在")
    scope = await get_user_data_scope(db, current)
    if scope == "own" and getattr(m, "created_by", None) != current.id:
        raise HTTPException(403, "无权限")
    if m.deployed:
        raise HTTPException(400, "模型已部署")
    node_id = body.node_id if body else None
    prompt_template_id = body.prompt_template_id if body else None
    gpu_indexes = list(body.gpu_indexes) if body and body.gpu_indexes else []
    if prompt_template_id:
        tr = await db.execute(select(PromptTemplate).where(PromptTemplate.id == prompt_template_id, PromptTemplate.is_active == 1))
        if not tr.scalar_one_or_none():
            raise HTTPException(400, "提示词模板不存在或未启用")
        m.prompt_template_id = prompt_template_id
    deployed_node_id = None
    endpoint = f"http://localhost:8000/v1/models/{m.name.replace(' ', '-')}-{uuid.uuid4().hex[:8]}"
    if node_id:
        nr = await db.execute(select(ComputeNode).where(ComputeNode.id == node_id, ComputeNode.status == "online"))
        node = nr.scalar_one_or_none()
        if not node:
            raise HTTPException(400, "所选算力节点不存在或非在线状态")
        deployed_node_id = node.id
        host = (node.host or "").strip() or "localhost"
        port = (node.port or 0) or 8000
        endpoint = f"http://{host}:{port}/v1/models/{m.name.replace(' ', '-')}-{uuid.uuid4().hex[:8]}"
        if gpu_indexes:
            valid_max = (node.device_count or 0) - 1
            for idx in gpu_indexes:
                if not isinstance(idx, int) or idx < 0 or (valid_max >= 0 and idx > valid_max):
                    raise HTTPException(400, f"GPU 索引 {idx} 越界，节点共 {node.device_count or 0} 卡")
    elif gpu_indexes:
        raise HTTPException(400, "未指定算力节点时不可选择 GPU")
    m.deployed = 1
    m.endpoint = endpoint
    m.deployed_node_id = deployed_node_id
    m.deployed_gpu_indexes = json.dumps(sorted(set(gpu_indexes))) if gpu_indexes else "[]"
    await db.commit()
    await log_audit(db, "model", "deploy", user_id=current.id, username=getattr(current, "username", ""), target_id=model_id, detail=m.name, ip=get_client_ip(request))
    await db.commit()
    return {
        "endpoint": endpoint,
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
    name = m.name
    await db.delete(m)
    await log_audit(db, "model", "delete", user_id=current.id, username=getattr(current, "username", ""), target_id=model_id, detail=name, ip=get_client_ip(request))
    await db.commit()
    return {"message": "删除成功"}
