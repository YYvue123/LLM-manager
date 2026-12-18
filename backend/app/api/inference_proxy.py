"""Public OpenAI-compatible inference proxy that applies model prompt templates."""
import asyncio
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.config import settings
from app.models import FinetunedModel, PromptTemplate
from app.services.real_model_env import apply_system_prompt, normalize_vendor, parse_public_model_id, public_model_id, xinference_endpoint
from app.services.inference_keys import resolve_inference_caller

router = APIRouter()
inference_security = HTTPBearer(auto_error=False, scheme_name="InferenceApiKey")


class InferenceChatRequest(BaseModel):
    """OpenAI 兼容请求；未列出的字段会原样转发给推理后端。"""
    model_config = ConfigDict(extra="allow")
    model: str = Field(..., description="已部署模型 serving UID；填 auto 则由平台调度", examples=["auto"])
    messages: list[Any] = Field(..., description="OpenAI 风格 messages", min_length=1)
    stream: bool = Field(False, description="true 时返回 SSE")
    strategy: Literal["least_busy", "round_robin", "priority"] | None = Field(
        None, description="仅 model=auto 时生效"
    )
    capabilities: list[str] | None = Field(None, description="能力 code，缩小自动调度候选")
    scenarios: list[str] | None = Field(None, description="场景 code，缩小自动调度候选")
    use_rules: bool | None = Field(None, description="是否启用关键词规则限定候选池")
    max_tokens: int | None = Field(None, ge=1, le=4096)
    temperature: float | None = Field(None, ge=0, le=2)
    top_p: float | None = Field(None, gt=0, le=1)


class InferenceCaller:
    def __init__(self, user_id: int | None, via: str):
        self.id = user_id or 0
        self.via = via


async def require_inference_api_key(
    credentials: HTTPAuthorizationCredentials | None = Depends(inference_security),
    db: AsyncSession = Depends(get_db),
) -> InferenceCaller:
    token = credentials.credentials if credentials else None
    user_id, via = await resolve_inference_caller(db, token)
    if not via:
        raise HTTPException(401, "无效的推理 API Key")
    return InferenceCaller(user_id, via)


@router.get(
    "/models",
    summary="列出可调用的已部署模型",
    description="仅返回平台管理且当前已部署的 serving UID，供公共 API 的 `model` 字段使用。需要推理 API Key。",
)
async def list_models(db: AsyncSession = Depends(get_db), _: InferenceCaller = Depends(require_inference_api_key)):
    result = await db.execute(
        select(FinetunedModel)
        .where(FinetunedModel.deployed == 1)
        .order_by(FinetunedModel.id.desc())
    )
    seen: set[str] = set()
    data = []
    for model in result.scalars():
        hardware = normalize_vendor(getattr(model, "hardware_type", None))
        model_uid = public_model_id(model.serving_name or "", hardware)
        if not model_uid or model_uid in seen:
            continue
        seen.add(model_uid)
        data.append({"id": model_uid, "object": "model", "owned_by": "llm-manager", "vendor": hardware})
    return {"object": "list", "data": data}


@router.post(
    "/chat/completions",
    summary="公共 Chat Completions",
    description=(
        "使用个人中心的推理 API Key，不要用登录 JWT。"
        "指定 serving UID 时注入模型绑定的系统提示词后转发；"
        "`model=auto` 或 `stream=true` 时走平台调度（strategy / capabilities / scenarios / use_rules）。"
    ),
)
async def chat_completions(
    body: InferenceChatRequest,
    db: AsyncSession = Depends(get_db),
    caller: InferenceCaller = Depends(require_inference_api_key),
):
    payload = body.model_dump(exclude_none=True)
    model_uid = str(payload.get("model") or "").strip()
    messages = payload.get("messages")
    if not model_uid or not isinstance(messages, list):
        raise HTTPException(400, "model 和 messages 为必填项")
    if model_uid=='auto' or payload.get('stream'):
        from pydantic import ValidationError
        from app.api.schedule import RoutedChat
        from app.services.inference_router import dispatch
        try: routed=RoutedChat.model_validate(payload)
        except ValidationError as exc: raise HTTPException(422,'Unsupported routed inference parameters') from exc
        current = caller if caller.via == "user" else None
        if current is None:
            raise HTTPException(401, "无效的推理 API Key")
        return await dispatch(db, current, routed)
    upstream_uid, hinted_vendor = parse_public_model_id(model_uid)
    result = await db.execute(
        select(FinetunedModel)
        .where(FinetunedModel.serving_name == upstream_uid, FinetunedModel.deployed == 1)
        .order_by(FinetunedModel.id.desc())
    )
    rows = list(result.scalars())
    if hinted_vendor:
        rows = [row for row in rows if normalize_vendor(row.hardware_type) == hinted_vendor]
    elif len({normalize_vendor(row.hardware_type) for row in rows}) > 1:
        rows = [row for row in rows if normalize_vendor(row.hardware_type) == "nvidia"]
    # Historical synchronization can leave duplicate metadata rows for one serving UID.
    model = rows[0] if rows else None
    if not model:
        raise HTTPException(404, "模型不存在或未部署")
    payload["model"] = upstream_uid
    model_uid = upstream_uid
    if model.prompt_template_id:
        template = (await db.execute(
            select(PromptTemplate).where(PromptTemplate.id == model.prompt_template_id, PromptTemplate.is_active == 1)
        )).scalar_one_or_none()
        if template and template.system_prompt:
            messages = apply_system_prompt(messages, template.system_prompt)
    payload["messages"] = messages
    from app.services.routing_runtime import tracked_request
    timeout=max(1,min(settings.ROUTING_REQUEST_TIMEOUT_SECONDS,600))
    try:
        async with tracked_request(public_model_id(upstream_uid, model.hardware_type), caller.id):
            async with httpx.AsyncClient(timeout=timeout) as client:
                response=await asyncio.wait_for(client.post(f"{xinference_endpoint(model.hardware_type)}/v1/chat/completions",json=payload),timeout)
                response.raise_for_status()
                return response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(exc.response.status_code,'Inference backend rejected the request') from exc
    except (httpx.TimeoutException,asyncio.TimeoutError) as exc:
        raise HTTPException(504,'Inference request timed out') from exc
    except httpx.HTTPError as exc:
        raise HTTPException(503,'Inference backend unavailable') from exc
