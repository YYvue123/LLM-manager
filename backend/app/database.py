from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool
from app.config import settings

_engine_kw: dict = {"echo": False}
if "sqlite" in (settings.DATABASE_URL or "").lower():
    # 避免多会话与后台任务并发写时连接池长时间占锁；busy 时等待更久
    _engine_kw["poolclass"] = NullPool
    _engine_kw["connect_args"] = {"timeout": 60.0}

engine = create_async_engine(settings.DATABASE_URL, **_engine_kw)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

async def init_db():
    from sqlalchemy import text
    from app.models import (  # noqa: F401
        User,
        InferenceApiKey,
        Dataset,
        Task,
        BaseModel,
        FinetunedModel,
        ModelEvaluation,
        Notification,
        NotificationRead,
        Role,
        Permission,
        AuditLog,
        Experiment,
        TaskTemplate,
        Capability,
        PromptTemplate,
        Scenario,
        RouteRule,
        ComputeNode,
        RemoteLlmConfig,
        EvalTask,
        EvalSample,
        EvalOutput,
        EvalMetric,
        EvalJudgement,
        EvalHumanReview,
        EvalSummary,
        RoutingState,
        RoutingLease,
        RoutingAttempt,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for table, col, sql in [
            ("users", "phone", "ALTER TABLE users ADD COLUMN phone VARCHAR(20) DEFAULT ''"),
            ("users", "email", "ALTER TABLE users ADD COLUMN email VARCHAR(255) DEFAULT ''"),
            ("users", "role", "ALTER TABLE users ADD COLUMN role VARCHAR(20) DEFAULT 'user'"),
            ("users", "updated_at", "ALTER TABLE users ADD COLUMN updated_at DATETIME"),
            ("users", "role_id", "ALTER TABLE users ADD COLUMN role_id INTEGER"),
            ("users", "avatar", "ALTER TABLE users ADD COLUMN avatar VARCHAR(255)"),
            ("users", "nickname", "ALTER TABLE users ADD COLUMN nickname VARCHAR(50)"),
            ("users", "created_by", "ALTER TABLE users ADD COLUMN created_by INTEGER"),
            ("datasets", "created_by", "ALTER TABLE datasets ADD COLUMN created_by INTEGER"),
            ("datasets", "parent_id", "ALTER TABLE datasets ADD COLUMN parent_id INTEGER"),
            ("datasets", "lineage", "ALTER TABLE datasets ADD COLUMN lineage VARCHAR(500) DEFAULT ''"),
            ("datasets", "quality_status", "ALTER TABLE datasets ADD COLUMN quality_status VARCHAR(32) DEFAULT 'draft'"),
            ("datasets", "quality_notes", "ALTER TABLE datasets ADD COLUMN quality_notes TEXT DEFAULT ''"),
            ("tasks", "created_by", "ALTER TABLE tasks ADD COLUMN created_by INTEGER"),
            ("base_models", "created_by", "ALTER TABLE base_models ADD COLUMN created_by INTEGER"),
            ("finetuned_models", "created_by", "ALTER TABLE finetuned_models ADD COLUMN created_by INTEGER"),
            ("tasks", "training_config", "ALTER TABLE tasks ADD COLUMN training_config TEXT DEFAULT '{}'"),
            ("finetuned_models", "training_config", "ALTER TABLE finetuned_models ADD COLUMN training_config TEXT DEFAULT '{}'"),
            ("tasks", "script_command", "ALTER TABLE tasks ADD COLUMN script_command TEXT DEFAULT ''"),
            ("tasks", "mlflow_metrics", "ALTER TABLE tasks ADD COLUMN mlflow_metrics TEXT DEFAULT '{}'"),
            ("finetuned_models", "mlflow_metrics", "ALTER TABLE finetuned_models ADD COLUMN mlflow_metrics TEXT DEFAULT '{}'"),
            ("tasks", "training_started_at", "ALTER TABLE tasks ADD COLUMN training_started_at DATETIME"),
            ("tasks", "training_duration_seconds", "ALTER TABLE tasks ADD COLUMN training_duration_seconds REAL"),
            ("tasks", "val_dataset_id", "ALTER TABLE tasks ADD COLUMN val_dataset_id INTEGER"),
            ("tasks", "experiment_id", "ALTER TABLE tasks ADD COLUMN experiment_id INTEGER"),
            ("tasks", "checkpoint_steps", "ALTER TABLE tasks ADD COLUMN checkpoint_steps TEXT DEFAULT '[]'"),
            ("tasks", "best_checkpoint_step", "ALTER TABLE tasks ADD COLUMN best_checkpoint_step INTEGER"),
            ("tasks", "early_stopped_at_step", "ALTER TABLE tasks ADD COLUMN early_stopped_at_step INTEGER"),
            ("base_models", "vram_gb", "ALTER TABLE base_models ADD COLUMN vram_gb REAL"),
            ("base_models", "quantization_type", "ALTER TABLE base_models ADD COLUMN quantization_type VARCHAR(32) DEFAULT ''"),
            ("base_models", "hardware_type", "ALTER TABLE base_models ADD COLUMN hardware_type VARCHAR(32) DEFAULT 'nvidia'"),
            ("base_models", "capability_tags", "ALTER TABLE base_models ADD COLUMN capability_tags VARCHAR(500) DEFAULT '[]'"),
            ("base_models", "scenario_tags", "ALTER TABLE base_models ADD COLUMN scenario_tags VARCHAR(500) DEFAULT '[]'"),
            ("base_models", "serving_name", "ALTER TABLE base_models ADD COLUMN serving_name VARCHAR(255) DEFAULT ''"),
            ("base_models", "deploy_config_json", "ALTER TABLE base_models ADD COLUMN deploy_config_json TEXT DEFAULT '{}'"),
            ("finetuned_models", "vram_gb", "ALTER TABLE finetuned_models ADD COLUMN vram_gb REAL"),
            ("finetuned_models", "quantization_type", "ALTER TABLE finetuned_models ADD COLUMN quantization_type VARCHAR(32) DEFAULT ''"),
            ("finetuned_models", "hardware_type", "ALTER TABLE finetuned_models ADD COLUMN hardware_type VARCHAR(32) DEFAULT 'nvidia'"),
            ("finetuned_models", "capability_tags", "ALTER TABLE finetuned_models ADD COLUMN capability_tags VARCHAR(500) DEFAULT '[]'"),
            ("finetuned_models", "scenario_tags", "ALTER TABLE finetuned_models ADD COLUMN scenario_tags VARCHAR(500) DEFAULT '[]'"),
            ("finetuned_models", "serving_name", "ALTER TABLE finetuned_models ADD COLUMN serving_name VARCHAR(255) DEFAULT ''"),
            ("finetuned_models", "deploy_config_json", "ALTER TABLE finetuned_models ADD COLUMN deploy_config_json TEXT DEFAULT '{}'"),
            ("finetuned_models", "deployed_node_id", "ALTER TABLE finetuned_models ADD COLUMN deployed_node_id INTEGER"),
            ("finetuned_models", "prompt_template_id", "ALTER TABLE finetuned_models ADD COLUMN prompt_template_id INTEGER"),
            ("finetuned_models", "deployed_gpu_indexes", "ALTER TABLE finetuned_models ADD COLUMN deployed_gpu_indexes TEXT DEFAULT '[]'"),
            ("finetuned_models", "last_inference_at", "ALTER TABLE finetuned_models ADD COLUMN last_inference_at DATETIME"),
            ("finetuned_models", "last_inference_prompt", "ALTER TABLE finetuned_models ADD COLUMN last_inference_prompt TEXT DEFAULT ''"),
            ("finetuned_models", "last_inference_result", "ALTER TABLE finetuned_models ADD COLUMN last_inference_result TEXT DEFAULT ''"),
            ("tasks", "assigned_node_id", "ALTER TABLE tasks ADD COLUMN assigned_node_id INTEGER"),
            ("tasks", "assigned_gpu_indexes", "ALTER TABLE tasks ADD COLUMN assigned_gpu_indexes TEXT DEFAULT '[]'"),
            ("eval_tasks", "dataset_id", "ALTER TABLE eval_tasks ADD COLUMN dataset_id INTEGER"),
            ("eval_tasks", "baseline_model_id", "ALTER TABLE eval_tasks ADD COLUMN baseline_model_id INTEGER"),
            ("eval_tasks", "finetuned_model_id", "ALTER TABLE eval_tasks ADD COLUMN finetuned_model_id INTEGER"),
            ("eval_tasks", "created_by", "ALTER TABLE eval_tasks ADD COLUMN created_by INTEGER"),
            ("eval_tasks", "ingest_config_json", "ALTER TABLE eval_tasks ADD COLUMN ingest_config_json TEXT DEFAULT '{}'"),
            ("eval_tasks", "remote_reference_label", "ALTER TABLE eval_tasks ADD COLUMN remote_reference_label VARCHAR(255) DEFAULT '远程大模型 (Mock)'"),
            ("eval_tasks", "remote_reference_config_json", "ALTER TABLE eval_tasks ADD COLUMN remote_reference_config_json TEXT DEFAULT '{}'"),
            ("eval_tasks", "remote_llm_config_id", "ALTER TABLE eval_tasks ADD COLUMN remote_llm_config_id INTEGER"),
            ("eval_tasks", "status", "ALTER TABLE eval_tasks ADD COLUMN status VARCHAR(32) DEFAULT 'ready'"),
            ("eval_tasks", "runner_pid", "ALTER TABLE eval_tasks ADD COLUMN runner_pid INTEGER"),
            (
                "eval_tasks",
                "status_message",
                "ALTER TABLE eval_tasks ADD COLUMN status_message TEXT",
            ),
            ("eval_judgements", "axis", "ALTER TABLE eval_judgements ADD COLUMN axis VARCHAR(64) DEFAULT 'baseline_vs_finetuned'"),
            ("model_evaluations", "runner_pid", "ALTER TABLE model_evaluations ADD COLUMN runner_pid INTEGER"),
        ]:
            try:
                r = await conn.execute(text(f"PRAGMA table_info({table})"))
                cols = [row[1] for row in r.fetchall()]
                if col not in cols:
                    await conn.execute(text(sql))
            except Exception:
                pass


async def seed_rbac(db):
    """初始化 RBAC 角色与权限"""
    from sqlalchemy import select, text
    from app.models import Role, Permission
    from app.models.role import role_permission

    r = await db.execute(select(Role).limit(1))
    if r.scalar_one_or_none():
        return
    # 创建权限（从配置文件加载）
    from app.services.permission_loader import load_all_permissions
    perms_list = load_all_permissions()
    for resource, action, name in perms_list:
        p = Permission(code=f"{resource}:{action}", resource=resource, action=action, name=name)
        db.add(p)
    await db.flush()
    # 创建角色
    admin_role = Role(code="admin", name="管理员", data_scope="all")
    researcher_role = Role(code="researcher", name="研究员", data_scope="own")
    viewer_role = Role(code="viewer", name="访客", data_scope="all")
    db.add_all([admin_role, researcher_role, viewer_role])
    await db.flush()
    # 分配权限
    from app.services.rbac import RESEARCHER_PERMISSIONS, VIEWER_PERMISSIONS
    all_perms = await db.execute(select(Permission))
    perm_map = {p.code: p.id for p in all_perms.scalars().all()}
    admin_codes = [f"{r}:{a}" for r, a, _ in perms_list]
    for code in admin_codes:
        if code in perm_map:
            await db.execute(text(
                "INSERT OR IGNORE INTO role_permissions (role_id, permission_id) VALUES (:rid, :pid)"
            ), {"rid": admin_role.id, "pid": perm_map[code]})
    for code in RESEARCHER_PERMISSIONS:
        if code in perm_map:
            await db.execute(text(
                "INSERT OR IGNORE INTO role_permissions (role_id, permission_id) VALUES (:rid, :pid)"
            ), {"rid": researcher_role.id, "pid": perm_map[code]})
    for code in VIEWER_PERMISSIONS:
        if code in perm_map:
            await db.execute(text(
                "INSERT OR IGNORE INTO role_permissions (role_id, permission_id) VALUES (:rid, :pid)"
            ), {"rid": viewer_role.id, "pid": perm_map[code]})
    return True  # 表示进行了初始化


async def sync_permissions(db):
    """同步权限：从 permissions.json + permissions.discovered.json 自动加载，补充并确保 admin 拥有全部"""
    from sqlalchemy import select, text
    from app.models import Role, Permission
    from app.models.role import role_permission
    from app.services.permission_loader import load_all_permissions

    perms_list = load_all_permissions()
    all_codes = [f"{r}:{a}" for r, a, _ in perms_list]

    existing = await db.execute(select(Permission.code))
    existing_codes = {r[0] for r in existing.all()}
    for resource, action, name in perms_list:
        code = f"{resource}:{action}"
        if code not in existing_codes:
            db.add(Permission(code=code, resource=resource, action=action, name=name))
    await db.flush()

    r = await db.execute(select(Role).where(Role.code == "admin"))
    admin_role = r.scalar_one_or_none()
    if not admin_role:
        return
    all_perms = await db.execute(select(Permission))
    perm_map = {p.code: p.id for p in all_perms.scalars().all()}
    for code in all_codes:
        if code in perm_map:
            await db.execute(text(
                "INSERT OR IGNORE INTO role_permissions (role_id, permission_id) VALUES (:rid, :pid)"
            ), {"rid": admin_role.id, "pid": perm_map[code]})


async def seed_db():
    """创建默认用户和基础模型（若不存在）"""
    from sqlalchemy import select
    from app.models import User, BaseModel, Role
    from app.utils.auth import get_password_hash

    async with async_session() as db:
        await seed_rbac(db)
        await sync_permissions(db)
        r = await db.execute(select(Role).where(Role.code == "admin"))
        admin_role = r.scalar_one_or_none()
        r = await db.execute(select(User).where(User.username == "admin"))
        admin = r.scalar_one_or_none()
        if not admin:
            db.add(User(
                username="admin",
                password_hash=get_password_hash("admin123"),
                role="admin",
                role_id=admin_role.id if admin_role else None,
                email="admin@example.com"
            ))
            await db.commit()
        else:
            if getattr(admin, "role", None) != "admin":
                admin.role = "admin"
            if admin_role and getattr(admin, "role_id", None) is None:
                admin.role_id = admin_role.id
            await db.commit()
        # 迁移：为无 role_id 的用户设置默认 role_id
        r_roles = await db.execute(select(Role))
        roles_by_code = {ro.code: ro.id for ro in r_roles.scalars().all()}
        r_users = await db.execute(select(User).where(User.role_id.is_(None)))
        for u in r_users.scalars().all():
            code = getattr(u, "role", None) or "viewer"
            if code == "user":
                code = "viewer"
            if code in roles_by_code:
                u.role_id = roles_by_code[code]
            await db.commit()

        from app.services.inference_keys import ensure_all_users_have_keys
        await ensure_all_users_have_keys(db)

        r = await db.execute(select(BaseModel).limit(1))
        if not r.scalar_one_or_none():
            for item in [
                {"name": "Qwen2-7B", "source_path": "Qwen/Qwen2-7B", "version": "v1.0", "size_gb": 14, "description": "通义千问2 7B"},
                {"name": "LLaMA-3-8B", "source_path": "meta-llama/Llama-3.2-8B", "version": "v1.0", "size_gb": 16, "description": "Llama 3.2 8B"},
                {"name": "ChatGLM3-6B", "source_path": "THUDM/chatglm3-6b", "version": "v1.0", "size_gb": 12, "description": "ChatGLM3 6B"},
            ]:
                db.add(BaseModel(**item))
            await db.commit()

        from app.models import Capability, Scenario, PromptTemplate
        r = await db.execute(select(Capability).limit(1))
        if not r.scalar_one_or_none():
            for item in [
                {"code": "semantic_parsing", "name": "语义解析", "description": "文本/结构化语义理解", "sort_order": 10},
                {"code": "text_generation", "name": "文本生成", "description": "通用文本生成与补全", "sort_order": 20},
                {"code": "qa", "name": "问答", "description": "问答与知识检索", "sort_order": 30},
                {"code": "instruction_following", "name": "指令遵循", "description": "复杂指令理解与执行", "sort_order": 40},
                {"code": "reasoning", "name": "逻辑推理", "description": "多步推理与验证", "sort_order": 50},
            ]:
                db.add(Capability(**item))
            await db.commit()
        r = await db.execute(select(PromptTemplate).limit(1))
        if not r.scalar_one_or_none():
            for item in [
                {
                    "code": "general_chat",
                    "name": "通用对话",
                    "category": "chat",
                    "description": "适用于开放域多轮对话场景",
                    "system_prompt": "你是一个有帮助、准确且安全的 AI 助手。",
                    "model_family": "general",
                    "is_active": 1,
                },
                {
                    "code": "instruction_qa",
                    "name": "指令问答",
                    "category": "instruction",
                    "description": "适用于指令遵循与结构化问答",
                    "system_prompt": "请严格遵循用户指令，给出简洁、准确的回答。",
                    "model_family": "general",
                    "is_active": 1,
                },
                {
                    "code": "rag_qa",
                    "name": "RAG 知识库问答",
                    "category": "rag",
                    "description": "适用于知识库问答；检索上下文由调用方拼入用户消息",
                    "system_prompt": "你是企业知识库助手。请根据用户提供的上下文回答问题；若信息不足，请明确说明无法回答。",
                    "model_family": "general",
                    "is_active": 1,
                },
            ]:
                db.add(PromptTemplate(**item))
            await db.commit()
        r = await db.execute(select(Scenario).limit(1))
        if not r.scalar_one_or_none():
            for item in [
                {"code": "maintenance_decision", "name": "维修决策", "description": "维修建议与合规判断", "sort_order": 10},
                {"code": "dispatch", "name": "调度指令", "description": "运控调度与指令生成", "sort_order": 20},
                {"code": "manual_qa", "name": "手册查询", "description": "民航手册与规章问答", "sort_order": 30},
                {"code": "telegraph", "name": "电报解析", "description": "民航电报文本解析", "sort_order": 40},
            ]:
                db.add(Scenario(**item))
            await db.commit()

        from app.models import RouteRule
        r = await db.execute(select(RouteRule).limit(1))
        if not r.scalar_one_or_none():
            db.add(RouteRule(
                name="电报类输入",
                keyword_pattern="电报,telegraph,ACFT,航班",
                scenario_code="telegraph",
                capability_code="semantic_parsing",
                model_chain="[]",
                sort_order=10,
            ))
            db.add(RouteRule(
                name="维修类输入",
                keyword_pattern="维修,故障,更换,maintenance",
                scenario_code="maintenance_decision",
                capability_code="instruction_following",
                model_chain="[]",
                sort_order=20,
            ))
            await db.commit()

        from app.models import ComputeNode
        r = await db.execute(select(ComputeNode).limit(1))
        if not r.scalar_one_or_none():
            import socket
            db.add(ComputeNode(
                name="本地节点",
                host=socket.gethostname(),
                port=0,
                vendor="nvidia",
                device_count=4,
                labels="[]",
                status="online",
                capacity="{}",
            ))
            await db.commit()

        from app.services.comparative_eval_service import seed_demo_comparative_eval_if_empty
        if await seed_demo_comparative_eval_if_empty(db):
            await db.commit()

        from app.services.seed_multimodal_dataset import ensure_multimodal_eval_dataset
        await ensure_multimodal_eval_dataset(db)
        await db.commit()

async def get_db():
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
