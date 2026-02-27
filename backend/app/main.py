"""
LLM 微调平台 - FastAPI 主入口
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, datasets, tasks, models, base_models, users, dashboard
from app.database import init_db, seed_db

app = FastAPI(
    title="LLM 微调平台 API",
    description="企业内部 LLM 微调平台",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup():
    await init_db()
    await seed_db()

app.include_router(auth.router, prefix="/api/auth", tags=["认证"])
app.include_router(dashboard.router, prefix="/api/dashboard", tags=["仪表盘"])
app.include_router(datasets.router, prefix="/api/datasets", tags=["数据集"])
app.include_router(tasks.router, prefix="/api/tasks", tags=["任务"])
app.include_router(base_models.router, prefix="/api/base_models", tags=["基础模型"])
app.include_router(users.router, prefix="/api/users", tags=["用户管理"])
app.include_router(models.router, prefix="/api/models", tags=["微调模型"])
