"""提示词模板管理 API"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel as PydanticBase
from sqlalchemy import select, asc, desc, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import PromptTemplate, User, FinetunedModel
from app.api.deps import require_permission

router = APIRouter()

TEMPLATE_CATEGORIES = {
    "chat": "对话",
    "instruction": "指令遵循",
    "qa": "问答",
    "rag": "RAG 检索增强",
    "completion": "文本补全",
}

MODEL_FAMILIES = {
    "general": "通用",
    "qwen": "Qwen 系列",
    "llama": "LLaMA 系列",
    "chatglm": "ChatGLM 系列",
}


def _serialize_template(t: PromptTemplate) -> dict:
    return {
        "id": t.id,
        "code": t.code,
        "name": t.name,
        "category": t.category,
        "category_label": TEMPLATE_CATEGORIES.get(t.category, t.category),
        "description": t.description or "",
        "system_prompt": t.system_prompt or "",
        "model_family": t.model_family or "general",
        "model_family_label": MODEL_FAMILIES.get(t.model_family or "general", t.model_family),
        "is_active": bool(t.is_active),
        "created_by": t.created_by,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


class PromptTemplateCreate(PydanticBase):
    code: str
    name: str
    category: str = "chat"
    description: str = ""
    system_prompt: str = ""
    model_family: str = "general"
    is_active: bool = True


class PromptTemplateUpdate(PydanticBase):
    code: str | None = None
    name: str | None = None
    category: str | None = None
    description: str | None = None
    system_prompt: str | None = None
    model_family: str | None = None
    is_active: bool | None = None


@router.get("/meta")
async def get_template_meta(
    _: User = Depends(require_permission("prompt_template:list")),
):
    """模板分类与模型族元数据"""
    return {
        "categories": [{"value": k, "label": v} for k, v in TEMPLATE_CATEGORIES.items()],
        "model_families": [{"value": k, "label": v} for k, v in MODEL_FAMILIES.items()],
    }


@router.get("")
async def list_prompt_templates(
    search: str = Query("", description="搜索名称或 code"),
    category: str = Query("", description="模板分类"),
    is_active: str = Query("", description="true / false"),
    sort_by: str = Query("updated_at", description="updated_at, name, code"),
    sort_order: str = Query("desc", description="asc, desc"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("prompt_template:list")),
):
    q = select(PromptTemplate)
    if search:
        q = q.where(or_(PromptTemplate.name.contains(search), PromptTemplate.code.contains(search)))
    if category:
        q = q.where(PromptTemplate.category == category)
    if is_active == "true":
        q = q.where(PromptTemplate.is_active == 1)
    elif is_active == "false":
        q = q.where(PromptTemplate.is_active == 0)
    col_map = {
        "updated_at": PromptTemplate.updated_at,
        "name": PromptTemplate.name,
        "code": PromptTemplate.code,
        "created_at": PromptTemplate.created_at,
    }
    col = col_map.get(sort_by, PromptTemplate.updated_at)
    q = q.order_by(desc(col) if sort_order.lower() == "desc" else asc(col))
    r = await db.execute(q)
    items = r.scalars().all()
    return {"items": [_serialize_template(t) for t in items], "total": len(items)}


@router.get("/options")
async def list_prompt_template_options(
    active_only: bool = Query(True, description="仅返回启用的模板"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("prompt_template:list")),
):
    q = select(PromptTemplate)
    if active_only:
        q = q.where(PromptTemplate.is_active == 1)
    q = q.order_by(asc(PromptTemplate.name))
    r = await db.execute(q)
    items = r.scalars().all()
    return [
        {
            "id": t.id,
            "code": t.code,
            "name": t.name,
            "category": t.category,
            "category_label": TEMPLATE_CATEGORIES.get(t.category, t.category),
        }
        for t in items
    ]


@router.get("/{template_id}")
async def get_prompt_template(
    template_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("prompt_template:view")),
):
    r = await db.execute(select(PromptTemplate).where(PromptTemplate.id == template_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "提示词模板不存在")
    return _serialize_template(t)


@router.post("")
async def create_prompt_template(
    data: PromptTemplateCreate,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("prompt_template:create")),
):
    if data.category not in TEMPLATE_CATEGORIES:
        raise HTTPException(400, f"无效分类，可选: {', '.join(TEMPLATE_CATEGORIES.keys())}")
    r = await db.execute(select(PromptTemplate).where(PromptTemplate.code == data.code))
    if r.scalar_one_or_none():
        raise HTTPException(400, "模板 code 已存在")
    now = datetime.utcnow()
    t = PromptTemplate(
        code=data.code,
        name=data.name,
        category=data.category,
        description=data.description,
        system_prompt=data.system_prompt,
        user_prompt_template="",
        variables="[]",
        model_family=data.model_family,
        is_active=1 if data.is_active else 0,
        created_by=current.id,
        created_at=now,
        updated_at=now,
    )
    db.add(t)
    await db.commit()
    await db.refresh(t)
    return _serialize_template(t)


@router.put("/{template_id}")
async def update_prompt_template(
    template_id: int,
    data: PromptTemplateUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("prompt_template:edit")),
):
    r = await db.execute(select(PromptTemplate).where(PromptTemplate.id == template_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "提示词模板不存在")
    if data.code is not None:
        r2 = await db.execute(
            select(PromptTemplate).where(PromptTemplate.code == data.code, PromptTemplate.id != template_id)
        )
        if r2.scalar_one_or_none():
            raise HTTPException(400, "模板 code 已存在")
        t.code = data.code
    if data.name is not None:
        t.name = data.name
    if data.category is not None:
        if data.category not in TEMPLATE_CATEGORIES:
            raise HTTPException(400, f"无效分类，可选: {', '.join(TEMPLATE_CATEGORIES.keys())}")
        t.category = data.category
    if data.description is not None:
        t.description = data.description
    if data.system_prompt is not None:
        t.system_prompt = data.system_prompt
    if data.model_family is not None:
        t.model_family = data.model_family
    if data.is_active is not None:
        t.is_active = 1 if data.is_active else 0
    t.updated_at = datetime.utcnow()
    await db.commit()
    return {"message": "更新成功"}


@router.delete("/{template_id}")
async def delete_prompt_template(
    template_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("prompt_template:delete")),
):
    r = await db.execute(select(PromptTemplate).where(PromptTemplate.id == template_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "提示词模板不存在")
    mr = await db.execute(
        select(FinetunedModel.id).where(FinetunedModel.prompt_template_id == template_id).limit(1)
    )
    if mr.scalar_one_or_none():
        raise HTTPException(400, "该模板已被微调模型引用，无法删除")
    await db.delete(t)
    await db.commit()
    return {"message": "删除成功"}


@router.post("/{template_id}/preview")
async def preview_prompt_template(
    template_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("prompt_template:view")),
):
    """预览 System 提示词；用户消息由调用方在运行时传入"""
    r = await db.execute(select(PromptTemplate).where(PromptTemplate.id == template_id))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "提示词模板不存在")
    system = t.system_prompt or ""
    return {
        "system_prompt": system,
        "messages": [{"role": "system", "content": system}] if system.strip() else [],
    }
