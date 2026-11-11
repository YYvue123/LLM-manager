"""
LLM 微调平台 - FastAPI 主入口
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse

from app.api import auth, datasets, tasks, models, base_models, users, dashboard, notifications, roles, system_monitor, audit, experiments, task_templates, evaluations, comparative_eval, capabilities, scenarios, schedule, semantic_router, compute_nodes, prompt_templates, inference_proxy
from app.database import init_db, seed_db
from app.config import settings
from app.exceptions import register_exception_handlers
from app.logging_config import setup_logging
from app.middleware.logging_middleware import LoggingMiddleware
from app.openapi_meta import API_DESCRIPTION, OPENAPI_TAGS

setup_logging(
    level=settings.LOG_LEVEL,
    log_dir=settings.LOG_DIR,
    max_bytes=settings.LOG_MAX_BYTES,
    backup_count=settings.LOG_BACKUP_COUNT,
)

app = FastAPI(
    title="LLM 微调平台 API",
    description=API_DESCRIPTION,
    version="1.0.0",
    swagger_ui_parameters={"persistAuthorization": True, "docExpansion": "list"},
)

register_exception_handlers(app)

app.add_middleware(LoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup():
    import logging
    import os
    from app.config import settings
    log = logging.getLogger(__name__)
    log.info("启动中: 创建目录、初始化数据库...")
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    os.makedirs(settings.MODELS_DIR, exist_ok=True)
    os.makedirs(settings.LOG_DIR, exist_ok=True)
    await init_db()
    await seed_db()
    from app.services.evaluation_runner import recover_orphaned_evaluations
    from app.services.comparative_eval_ingest import recover_orphaned_ingests
    recovered = await recover_orphaned_evaluations()
    if recovered:
        log.info("已收口 %s 个进程已退出的评估任务", recovered)
    recovered_ingests = await recover_orphaned_ingests()
    if recovered_ingests:
        log.info("已收口 %s 个进程已退出的人工评估灌入", recovered_ingests)
    log.info("启动完成: UPLOAD_DIR=%s, MODELS_DIR=%s, LOG_DIR=%s", settings.UPLOAD_DIR, settings.MODELS_DIR, settings.LOG_DIR)

app.include_router(auth.router, prefix="/api/auth", tags=["认证"])
app.include_router(dashboard.router, prefix="/api/dashboard", tags=["仪表盘"])
app.include_router(datasets.router, prefix="/api/datasets", tags=["数据集"])
app.include_router(tasks.router, prefix="/api/tasks", tags=["任务"])
app.include_router(base_models.router, prefix="/api/base_models", tags=["基础模型"])
app.include_router(users.router, prefix="/api/users", tags=["用户管理"])
app.include_router(models.router, prefix="/api/models", tags=["微调模型"])
app.include_router(notifications.router, prefix="/api/notifications", tags=["通知管理"])
app.include_router(roles.router, prefix="/api/roles", tags=["角色管理"])
app.include_router(system_monitor.router, prefix="/api/system", tags=["系统监控"])
app.include_router(audit.router, prefix="/api/audit", tags=["操作审计"])
app.include_router(experiments.router, prefix="/api/experiments", tags=["实验分组"])
app.include_router(task_templates.router, prefix="/api/task-templates", tags=["任务模板"])
app.include_router(evaluations.router, prefix="/api/evaluations", tags=["模型评估"])
app.include_router(comparative_eval.router, prefix="/api/comparative-eval", tags=["对比评估"])
app.include_router(capabilities.router, prefix="/api/capabilities", tags=["能力分类"])
app.include_router(prompt_templates.router, prefix="/api/prompt-templates", tags=["提示词模板"])
app.include_router(scenarios.router, prefix="/api/scenarios", tags=["业务场景"])
app.include_router(schedule.router, prefix="/api/schedule", tags=["模型调度"])
app.include_router(semantic_router.router, prefix="/api/semantic-route", tags=["语义路由"])
app.include_router(compute_nodes.router, prefix="/api/compute-nodes", tags=["算力节点"])
app.include_router(inference_proxy.router, prefix="/inference/v1", tags=["公网推理"])


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
        tags=OPENAPI_TAGS,
    )
    schema["servers"] = [{"url": "/", "description": "当前站点（经 Nginx 反代时与浏览器同源）"}]
    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi


@app.get("/api/openapi.json", include_in_schema=False)
async def openapi_via_api_proxy():
    """供前端文档页通过已有 /api 反代加载 OpenAPI。"""
    return JSONResponse(app.openapi())
