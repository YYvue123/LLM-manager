"""模型调度 API - 能力检索 + 负载感知调度"""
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
    source: str = Query("both", description="base | finetuned | both"),
    max_vram_gb: float | None = Query(None, description="最大显存 GB"),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("schedule:view")),
):
    """按能力/场景检索模型候选（不排序）"""
    capability_codes = [x.strip() for x in capability.split(",") if x.strip()]
    scenario_codes = [x.strip() for x in scenario.split(",") if x.strip()]
    items = await search_candidates(db, capability_codes, scenario_codes, source, max_vram_gb, limit)
    return {"items": items}


@router.get("/schedule")
async def api_schedule(
    capability: str = Query("", description="能力 code，多个逗号分隔"),
    scenario: str = Query("", description="场景 code，多个逗号分隔"),
    source: str = Query("both", description="base | finetuned | both"),
    max_vram_gb: float | None = Query(None),
    top_k: int = Query(5, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("schedule:view")),
):
    """能力匹配 + 负载感知调度，返回推荐模型列表与当前 GPU 负载"""
    capability_codes = [x.strip() for x in capability.split(",") if x.strip()]
    scenario_codes = [x.strip() for x in scenario.split(",") if x.strip()]
    return await schedule_rank(db, capability_codes, scenario_codes, source, max_vram_gb, top_k)


@router.get("/gpu-load")
async def api_gpu_load(
    _: User = Depends(require_permission("schedule:view")),
):
    """获取当前 GPU 负载（供调度/前端展示）"""
    return await get_gpu_load_for_schedule()
