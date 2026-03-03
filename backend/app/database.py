from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.config import settings

engine = create_async_engine(settings.DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

async def init_db():
    from sqlalchemy import text
    from app.models import User, Dataset, Task, BaseModel, FinetunedModel, ModelEvaluation, Notification, NotificationRead, Role, Permission, AuditLog, Experiment, TaskTemplate  # noqa: F401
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

        r = await db.execute(select(BaseModel).limit(1))
        if not r.scalar_one_or_none():
            for item in [
                {"name": "Qwen2-7B", "source_path": "Qwen/Qwen2-7B", "version": "v1.0", "size_gb": 14, "description": "通义千问2 7B"},
                {"name": "LLaMA-3-8B", "source_path": "meta-llama/Llama-3.2-8B", "version": "v1.0", "size_gb": 16, "description": "Llama 3.2 8B"},
                {"name": "ChatGLM3-6B", "source_path": "THUDM/chatglm3-6b", "version": "v1.0", "size_gb": 12, "description": "ChatGLM3 6B"},
            ]:
                db.add(BaseModel(**item))
            await db.commit()

async def get_db():
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
