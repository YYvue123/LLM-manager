"""Public OpenAI-compatible inference proxy that applies model prompt templates."""
import httpx
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import FinetunedModel, PromptTemplate
from app.services.real_model_env import xinference_endpoint

router = APIRouter()


@router.get("/models")
async def list_models(db: AsyncSession = Depends(get_db)):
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
async def chat_completions(payload: dict = Body(...), db: AsyncSession = Depends(get_db)):
    model_uid = str(payload.get("model") or "").strip()
    messages = payload.get("messages")
    if not model_uid or not isinstance(messages, list):
        raise HTTPException(400, "model 和 messages 为必填项")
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
            # The bound template is the authoritative system instruction for public calls.
            messages = [{"role": "system", "content": template.system_prompt}] + [m for m in messages if m.get("role") != "system"]
    payload["messages"] = messages
    async with httpx.AsyncClient(timeout=180.0) as client:
        response = await client.post(f"{xinference_endpoint()}/v1/chat/completions", json=payload)
    if response.is_error:
        raise HTTPException(response.status_code, response.text)
    return response.json()
