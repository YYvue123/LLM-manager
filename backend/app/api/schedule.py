"""模型调度 API - 能力检索 + 负载感知调度"""
from typing import Literal
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.api.deps import require_permission
from app.services.model_scheduler import schedule_rank, search_candidates, get_gpu_load_for_schedule

router = APIRouter()


@router.get("/candidates")
async def api_search_candidates(
    capability: str = Query("", description="能力 code，多个逗号分隔"),
    scenario: str = Query("", description="场景 code，多个逗号分隔"),
    source: Literal["base","finetuned","both"] = Query("both", description="base | finetuned | both"),
    max_vram_gb: float | None = Query(None, description="最大显存 GB"),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("schedule:view")),
):
    """按能力/场景检索模型候选（不排序）"""
    capability_codes = [x.strip() for x in capability.split(",") if x.strip()]
    scenario_codes = [x.strip() for x in scenario.split(",") if x.strip()]
    items = await search_candidates(db, capability_codes, scenario_codes, source, max_vram_gb, limit,current=current)
    return {"items": items}


@router.get("/schedule")
async def api_schedule(
    capability: str = Query("", description="能力 code，多个逗号分隔"),
    scenario: str = Query("", description="场景 code，多个逗号分隔"),
    source: Literal["base","finetuned","both"] = Query("both", description="base | finetuned | both"),
    max_vram_gb: float | None = Query(None),
    strategy: Literal["least_busy","round_robin","priority"] = Query("least_busy"),
    top_k: int = Query(5, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_permission("schedule:view")),
):
    """能力匹配 + 负载感知调度，返回推荐模型列表与当前 GPU 负载"""
    capability_codes = [x.strip() for x in capability.split(",") if x.strip()]
    scenario_codes = [x.strip() for x in scenario.split(",") if x.strip()]
    return await schedule_rank(db, capability_codes, scenario_codes, source, max_vram_gb, top_k,current=current,strategy=strategy)


@router.get("/gpu-load")
async def api_gpu_load(
    current: User = Depends(require_permission("schedule:view")),
):
    """获取当前 GPU 负载（供调度/前端展示）"""
    return await get_gpu_load_for_schedule()


from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, func
from app.models.routing import RoutingAttempt
from app.services.rbac import get_user_data_scope
from app.services.inference_router import dispatch

class RoutedMessage(BaseModel):
    model_config=ConfigDict(extra='forbid')
    role: Literal['system','user','assistant']
    content: str | list[dict]

class RoutedChat(BaseModel):
    model_config=ConfigDict(extra='forbid')
    model: str=Field('auto',max_length=255)
    messages: list[RoutedMessage]=Field(min_length=1,max_length=32)
    stream: bool=False
    strategy: Literal['least_busy','round_robin','priority']='least_busy'
    source: Literal['base','finetuned','both']='both'
    capabilities: list[str]=Field(default_factory=list,max_length=20)
    scenarios: list[str]=Field(default_factory=list,max_length=20)
    use_rules: bool=False
    max_tokens: int=Field(256,ge=1,le=4096)
    temperature: float=Field(0.0,ge=0,le=2)
    top_p: float=Field(1.0,gt=0,le=1)

@router.post('/chat/completions',dependencies=[Depends(require_permission('schedule:view'))])
async def routed_chat(body:RoutedChat,db:AsyncSession=Depends(get_db),
                      current:User=Depends(require_permission('model:inference'))):
    return await dispatch(db,current,body)

@router.get('/requests')
async def routing_requests(limit:int=Query(20,ge=1,le=100),page:int=Query(1,ge=1),
                           db:AsyncSession=Depends(get_db),
                           current:User=Depends(require_permission('schedule:view'))):
    filters=[]
    if await get_user_data_scope(db,current)=='own':
        filters.append(RoutingAttempt.user_id==current.id)
    total=await db.scalar(select(func.count()).select_from(RoutingAttempt).where(*filters))
    query=(select(RoutingAttempt,User.username).outerjoin(User,User.id==RoutingAttempt.user_id)
           .where(*filters).order_by(RoutingAttempt.id.desc()).offset((page-1)*limit).limit(limit))
    rows=(await db.execute(query)).all()
    return {'items':[dict(id=row.id,request_id=row.request_id,model_uid=row.uid,status=row.status,
                    user_id=row.user_id,
                    caller=username or ('公共 API / 系统调用' if row.user_id==0 else f'已删除用户 #{row.user_id}'),
                    latency_ms=row.latency_ms,created_at=row.created_at) for row,username in rows],
            'total':total,'page':page,'page_size':limit}
