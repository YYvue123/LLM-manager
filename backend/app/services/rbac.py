"""RBAC 权限定义与工具"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User, Role, Permission
from app.models.role import role_permission


def _get_permissions():
    """从配置加载权限，保持兼容"""
    try:
        from app.services.permission_loader import load_all_permissions
        return load_all_permissions()
    except Exception:
        return _PERMISSIONS_FALLBACK


# 兜底：配置加载失败时使用
_PERMISSIONS_FALLBACK = [
    ("dashboard", "view", "仪表盘查看"),
    ("dataset", "list", "数据集列表"),
    ("dataset", "view", "数据集详情"),
    ("dataset", "create", "数据集上传"),
    ("dataset", "delete", "数据集删除"),
    ("base_model", "list", "基础模型列表"),
    ("base_model", "view", "基础模型详情"),
    ("base_model", "create", "基础模型添加"),
    ("base_model", "edit", "基础模型编辑"),
    ("base_model", "delete", "基础模型删除"),
    ("task", "list", "任务列表"),
    ("task", "view", "任务详情"),
    ("task", "create", "任务创建"),
    ("task", "stop", "任务停止"),
    ("task", "delete", "任务删除"),
    ("model", "list", "微调模型列表"),
    ("model", "view", "微调模型详情"),
    ("model", "deploy", "模型部署"),
    ("model", "undeploy", "模型停止部署"),
    ("model", "delete", "微调模型删除"),
    ("user", "list", "用户列表"),
    ("user", "view", "用户详情"),
    ("user", "create", "用户创建"),
    ("user", "edit", "用户编辑"),
    ("user", "delete", "用户删除"),
    ("notification", "list", "通知管理"),
    ("notification", "create", "通知发送"),
    ("notification", "delete", "通知删除"),
    ("notification", "view_mine", "我的通知"),
    ("role", "list", "角色列表"),
    ("role", "view", "角色详情"),
    ("role", "edit", "角色权限配置"),
]


def _admin_permissions():
    return [f"{r}:{a}" for r, a, _ in _get_permissions()]

# researcher 权限
RESEARCHER_PERMISSIONS = [
    "dashboard:view",
    "dataset:list", "dataset:view", "dataset:create", "dataset:delete",
    "base_model:list", "base_model:view",
    "task:list", "task:view", "task:create", "task:stop", "task:delete",
    "model:list", "model:view", "model:inference", "model:download", "model:deploy", "model:undeploy", "model:delete", "model:evaluate", "model:comparative_eval", "model:eval_review", "model:edit",
    "capability:list", "capability:view", "capability:create", "capability:edit", "capability:delete",
    "prompt_template:list", "prompt_template:view", "prompt_template:create", "prompt_template:edit", "prompt_template:delete",
    "scenario:list", "scenario:view", "scenario:create", "scenario:edit", "scenario:delete",
    "schedule:view",
    "compute_node:list", "compute_node:view", "compute_node:create", "compute_node:edit", "compute_node:delete",
    "experiment:list", "experiment:create",
    "task_template:list", "task_template:create",
    "notification:view_mine",
]

# viewer 权限（只读）
VIEWER_PERMISSIONS = [
    "dashboard:view",
    "dataset:list", "dataset:view",
    "base_model:list", "base_model:view",
    "task:list", "task:view",
    "model:list", "model:view", "model:inference", "model:download", "model:comparative_eval",
    "capability:list", "capability:view",
    "prompt_template:list", "prompt_template:view",
    "scenario:list", "scenario:view",
    "schedule:view",
    "compute_node:list", "compute_node:view",
    "experiment:list",
    "task_template:list",
    "notification:view_mine",
]

# 用户个人中心始终可访问（view self）
USER_SELF_PERMISSIONS = ["user:view"]


async def get_user_permissions(db: AsyncSession, user: User) -> set[str]:
    """获取用户权限码集合。admin 或 role_code=admin 拥有全部权限。"""
    if getattr(user, "role", None) == "admin":
        return set(_admin_permissions())
    role = None
    if getattr(user, "role_id", None):
        r = await db.execute(select(Role).where(Role.id == user.role_id))
        role = r.scalar_one_or_none()
    if not role and getattr(user, "role", None):
        r = await db.execute(select(Role).where(Role.code == user.role))
        role = r.scalar_one_or_none()
    if not role:
        return set(VIEWER_PERMISSIONS) | set(USER_SELF_PERMISSIONS)
    if role.code == "admin":
        return set(_admin_permissions())
    perms = await db.execute(
        select(Permission.code)
        .select_from(Permission)
        .join(role_permission, Permission.id == role_permission.c.permission_id)
        .where(role_permission.c.role_id == role.id)
    )
    codes = {p[0] for p in perms.all()}
    codes.update(USER_SELF_PERMISSIONS)
    return codes


def get_role_code(user: User) -> str:
    """获取用户角色 code，兼容旧 role 字段"""
    if getattr(user, "role", None) == "admin":
        return "admin"
    return getattr(user, "role", "viewer") or "viewer"


def dataset_visible_under_data_scope(created_by: int | None, user_id: int, scope: str) -> bool:
    """在 data_scope=own 时，数据集是否可见：本人创建，或平台内置种子（created_by 为空）。"""
    if scope != "own":
        return True
    if created_by is None:
        return True
    return created_by == user_id


def dataset_deletable_under_data_scope(created_by: int | None, user_id: int, scope: str) -> bool:
    """在 data_scope=own 时，是否允许删除：仅本人创建；平台种子不可由 own 用户删除。"""
    if scope != "own":
        return True
    if created_by is None:
        return False
    return created_by == user_id


async def get_user_data_scope(db: AsyncSession, user: User) -> str:
    """获取用户数据范围：all | own"""
    if getattr(user, "role", None) == "admin":
        return "all"
    role = None
    if getattr(user, "role_id", None):
        r = await db.execute(select(Role).where(Role.id == user.role_id))
        role = r.scalar_one_or_none()
    if not role and getattr(user, "role", None):
        r = await db.execute(select(Role).where(Role.code == user.role))
        role = r.scalar_one_or_none()
    if not role:
        return "all"
    return role.data_scope or "all"
