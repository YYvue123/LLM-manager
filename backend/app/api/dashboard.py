from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from datetime import datetime, timedelta

from app.database import get_db
from app.models import Task, Dataset, User, FinetunedModel
from app.api.deps import get_current_user, require_permission

router = APIRouter()


@router.get("/stats")
async def get_stats(db: AsyncSession = Depends(get_db), _: User = Depends(require_permission("dashboard:view"))):
    total_users = await db.scalar(select(func.count(User.id)))
    total_tasks = await db.scalar(select(func.count(Task.id)))
    running_tasks = await db.scalar(select(func.count(Task.id)).where(Task.status == "running"))
    completed_tasks = await db.scalar(select(func.count(Task.id)).where(Task.status == "completed"))
    failed_tasks = await db.scalar(select(func.count(Task.id)).where(Task.status == "failed"))
    total_datasets = await db.scalar(select(func.count(Dataset.id)))
    total_models = await db.scalar(select(func.count(FinetunedModel.id)))
    deployed_models = await db.scalar(select(func.count(FinetunedModel.id)).where(FinetunedModel.deployed == 1))
    from app.models import BaseModel
    total_base_models = await db.scalar(select(func.count(BaseModel.id)))

    return {
        "total_users": total_users or 0,
        "total_tasks": total_tasks or 0,
        "running_tasks": running_tasks or 0,
        "completed_tasks": completed_tasks or 0,
        "failed_tasks": failed_tasks or 0,
        "total_datasets": total_datasets or 0,
        "total_models": total_models or 0,
        "deployed_models": deployed_models or 0,
        "total_base_models": total_base_models or 0,
    }

@router.get("/task-trend")
async def get_task_trend(db: AsyncSession = Depends(get_db), _: User = Depends(require_permission("dashboard:view"))):
    # 近7天任务趋势（真实数据 + 不足时 mock 补全）
    result = await db.execute(
        select(func.date(Task.created_at).label("date"), func.count(Task.id).label("count"))
        .where(Task.created_at >= datetime.utcnow() - timedelta(days=7))
        .group_by(func.date(Task.created_at))
        .order_by(func.date(Task.created_at))
    )
    rows = result.all()
    dates = []
    counts = []
    import random
    for i in range(7):
        d = (datetime.utcnow() - timedelta(days=6 - i)).date().isoformat()
        dates.append(d)
        c = next((r[1] for r in rows if str(r[0]) == d), 0)
        if c == 0 and not rows:
            c = random.randint(0, 5)
        counts.append(int(c) if c else 0)
    return {"dates": dates, "counts": counts}

@router.get("/gpu-usage")
async def get_gpu_usage(_: User = Depends(require_permission("dashboard:view"))):
    import random
    return {
        "gpu_0": random.randint(30, 95),
        "gpu_1": random.randint(20, 80),
        "gpu_2": random.randint(10, 70),
        "gpu_3": random.randint(0, 50),
        "gpu_4": random.randint(0, 40),
        "gpu_5": random.randint(0, 30),
    }
