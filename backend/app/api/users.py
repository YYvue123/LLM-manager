"""用户管理 API - 管理员可见所有，普通用户仅可见自己"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from pydantic import BaseModel

from app.database import get_db
from app.models import User
from app.api.deps import get_current_user, require_admin
from app.utils.auth import get_password_hash

router = APIRouter()


class UserCreate(BaseModel):
    username: str
    password: str
    phone: str = ""
    email: str = ""
    role: str = "user"


class UserUpdate(BaseModel):
    phone: str | None = None
    email: str | None = None
    role: str | None = None
    password: str | None = None  # 修改密码时填写


@router.get("")
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    search: str = Query(""),
    role: str = Query(""),
    db: AsyncSession = Depends(get_db),
    current: User = Depends(get_current_user),
):
    """管理员返回所有用户，普通用户仅返回自己"""
    if getattr(current, "role", None) != "admin":
        items = [current]
        return {
            "items": [_user_to_dict(current)],
            "total": 1,
        }
    q = select(User)
    if search:
        q = q.where(
            or_(
                User.username.contains(search),
                User.phone.contains(search),
                User.email.contains(search),
            )
        )
    if role:
        q = q.where(User.role == role)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    q = q.offset((page - 1) * page_size).limit(page_size).order_by(User.created_at.desc())
    result = await db.execute(q)
    users = result.scalars().all()
    return {
        "items": [_user_to_dict(u) for u in users],
        "total": total or 0,
    }


def _user_to_dict(u: User, include_password_hash: bool = False) -> dict:
    d = {
        "id": u.id,
        "username": u.username,
        "phone": u.phone or "",
        "email": u.email or "",
        "role": getattr(u, "role", None) or "user",
        "created_at": u.created_at.isoformat(),
        "updated_at": getattr(u, "updated_at", u.created_at).isoformat() if getattr(u, "updated_at", None) else u.created_at.isoformat(),
    }
    return d


@router.get("/me")
async def get_me(current: User = Depends(get_current_user)):
    return _user_to_dict(current)


@router.get("/{user_id}")
async def get_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(get_current_user),
):
    if getattr(current, "role", None) != "admin" and current.id != user_id:
        raise HTTPException(403, "无权限查看其他用户")
    result = await db.execute(select(User).where(User.id == user_id))
    u = result.scalar_one_or_none()
    if not u:
        raise HTTPException(404, "用户不存在")
    return _user_to_dict(u)


@router.post("")
async def create_user(
    data: UserCreate,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_admin),
):
    result = await db.execute(select(User).where(User.username == data.username))
    if result.scalar_one_or_none():
        raise HTTPException(400, "用户名已存在")
    u = User(
        username=data.username,
        password_hash=get_password_hash(data.password),
        phone=data.phone or "",
        email=data.email or "",
        role=data.role if data.role in ("admin", "user") else "user",
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return _user_to_dict(u)


@router.put("/{user_id}")
async def update_user(
    user_id: int,
    data: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(get_current_user),
):
    if getattr(current, "role", None) != "admin" and current.id != user_id:
        raise HTTPException(403, "无权限修改其他用户")
    result = await db.execute(select(User).where(User.id == user_id))
    u = result.scalar_one_or_none()
    if not u:
        raise HTTPException(404, "用户不存在")
    if getattr(current, "role", None) != "admin":
        # 普通用户只能改自己的 phone、email、password，不能改 role
        if data.phone is not None:
            u.phone = data.phone
        if data.email is not None:
            u.email = data.email
        if data.password:
            u.password_hash = get_password_hash(data.password)
    elif getattr(current, "role", None) == "admin":
        if data.phone is not None:
            u.phone = data.phone
        if data.email is not None:
            u.email = data.email
        if data.role is not None and data.role in ("admin", "user"):
            u.role = data.role
        if data.password:
            u.password_hash = get_password_hash(data.password)
    await db.commit()
    await db.refresh(u)
    return _user_to_dict(u)


@router.delete("/{user_id}")
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(require_admin),
):
    if current.id == user_id:
        raise HTTPException(400, "不能删除自己")
    result = await db.execute(select(User).where(User.id == user_id))
    u = result.scalar_one_or_none()
    if not u:
        raise HTTPException(404, "用户不存在")
    await db.delete(u)
    await db.commit()
    return {"message": "删除成功"}
