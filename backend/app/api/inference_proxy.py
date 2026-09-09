"""Public OpenAI-compatible inference proxy that applies model prompt templates."""
import secrets
import asyncio
import httpx
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.config import get_inference_api_key, settings
from app.models import FinetunedModel, PromptTemplate
from app.services.real_model_env import apply_system_prompt, xinference_endpoint

router = APIRouter()
inference_security = HTTPBearer(auto_error=False)


async def require_inference_api_key(
    credentials: HTTPAuthorizationCredentials | None = Depends(inference_security),
) -> None:
    api_key = get_inference_api_key()
    if not credentials or not secrets.compare_digest(credentials.credentials, api_key):
        raise HTTPException(401, "无效的推理 API Key")


@router.get("/models")
async def list_models(db: AsyncSession = Depends(get_db), _: None = Depends(require_inference_api_key)):
    """Expose only platform-managed, currently deployed model UIDs."""
    result = await db.execute(
        select(FinetunedModel)
        .where(FinetunedModel.deployed == 1)
        .order_by(FinetunedModel.id.desc())
    )
    seen: set[str] = set()
    data = []
    for model in result.scalars():
        model_uid = (model.serving_name or "").strip()
        if not model_uid or model_uid in seen:
            continue
        seen.add(model_uid)
        data.append({"id": model_uid, "object": "model", "owned_by": "llm-manager"})
    return {"object": "list", "data": data}


@router.post("/chat/completions")
async def chat_completions(
    payload: dict = Body(...),
    db: AsyncSession = Depends(get_db),
    _: None = Depends(require_inference_api_key),
):
    model_uid = str(payload.get("model") or "").strip()
    messages = payload.get("messages")
    if not model_uid or not isinstance(messages, list):
        raise HTTPException(400, "model 和 messages 为必填项")
    if model_uid=='auto' or payload.get('stream'):
        from pydantic import ValidationError
        from app.api.schedule import RoutedChat
        from app.services.inference_router import dispatch
        try: body=RoutedChat.model_validate(payload)
        except ValidationError as exc: raise HTTPException(422,'Unsupported routed inference parameters') from exc
        # This API key already authorizes access to all platform-managed serving models.
        return await dispatch(db,None,body)
    result = await db.execute(
        select(FinetunedModel)
        .where(FinetunedModel.serving_name == model_uid, FinetunedModel.deployed == 1)
        .order_by(FinetunedModel.id.desc())
    )
    # Historical synchronization can leave duplicate metadata rows for one serving UID.
    model = result.scalars().first()
    if not model:
        raise HTTPException(404, "模型不存在或未部署")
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
        async with tracked_request(model_uid):
            async with httpx.AsyncClient(timeout=timeout) as client:
                response=await asyncio.wait_for(client.post(f"{xinference_endpoint()}/v1/chat/completions",json=payload),timeout)
                response.raise_for_status()
                return response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(exc.response.status_code,'Inference backend rejected the request') from exc
    except (httpx.TimeoutException,asyncio.TimeoutError) as exc:
        raise HTTPException(504,'Inference request timed out') from exc
    except httpx.HTTPError as exc:
        raise HTTPException(503,'Inference backend unavailable') from exc
