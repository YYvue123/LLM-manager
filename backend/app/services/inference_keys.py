"""Per-user inference API keys (hashed + encrypted for owner copy)."""
from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.inference_api_key import InferenceApiKey


def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def encrypt_key(raw: str) -> str:
    return _fernet().encrypt(raw.encode("utf-8")).decode("ascii")


def decrypt_key(blob: str) -> str:
    if not blob:
        return ""
    try:
        return _fernet().decrypt(blob.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return ""


def generate_raw_key(user_id: int) -> str:
    return f"llm-u{user_id}-{secrets.token_urlsafe(24)}"


def key_prefix(raw: str) -> str:
    return (raw[:12] + "…") if len(raw) > 12 else raw


async def get_or_create_active_key(db: AsyncSession, user_id: int, name: str = "default") -> tuple[InferenceApiKey, str]:
    row = (
        await db.execute(
            select(InferenceApiKey)
            .where(InferenceApiKey.user_id == user_id, InferenceApiKey.revoked_at.is_(None))
            .order_by(InferenceApiKey.id.desc())
        )
    ).scalars().first()
    if row:
        plain = decrypt_key(row.key_enc)
        if plain:
            return row, plain
    raw = generate_raw_key(user_id)
    row = InferenceApiKey(
        user_id=user_id,
        name=name or "default",
        key_prefix=key_prefix(raw),
        key_hash=hash_key(raw),
        key_enc=encrypt_key(raw),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row, raw


async def create_key(db: AsyncSession, user_id: int, name: str = "default") -> tuple[InferenceApiKey, str]:
    raw = generate_raw_key(user_id)
    row = InferenceApiKey(
        user_id=user_id,
        name=(name or "default").strip()[:80],
        key_prefix=key_prefix(raw),
        key_hash=hash_key(raw),
        key_enc=encrypt_key(raw),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row, raw


async def ensure_all_users_have_keys(db: AsyncSession) -> None:
    from app.models import User
    ids = (await db.execute(select(User.id))).scalars().all()
    for uid in ids:
        await get_or_create_active_key(db, uid)


async def list_keys(db: AsyncSession, user_id: int) -> list[InferenceApiKey]:
    result = await db.execute(
        select(InferenceApiKey)
        .where(InferenceApiKey.user_id == user_id)
        .order_by(InferenceApiKey.id.desc())
    )
    return list(result.scalars().all())


async def revoke_key(db: AsyncSession, user_id: int, key_id: int) -> bool:
    row = (
        await db.execute(
            select(InferenceApiKey).where(InferenceApiKey.id == key_id, InferenceApiKey.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not row or row.revoked_at:
        return False
    row.revoked_at = datetime.utcnow()
    await db.commit()
    return True


async def resolve_inference_caller(db: AsyncSession, presented: str | None) -> tuple[int | None, str]:
    """Return (user_id, via='user'). Platform shared keys are no longer accepted."""
    token = (presented or "").strip()
    if not token:
        return None, ""
    digest = hash_key(token)
    row = (
        await db.execute(
            select(InferenceApiKey).where(
                InferenceApiKey.key_hash == digest,
                InferenceApiKey.revoked_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not row:
        return None, ""
    row.last_used_at = datetime.utcnow()
    await db.commit()
    return row.user_id, "user"


def serialize_key(row: InferenceApiKey, include_secret: str = "") -> dict:
    data = {
        "id": row.id,
        "name": row.name,
        "key_prefix": row.key_prefix,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
        "revoked": bool(row.revoked_at),
    }
    if include_secret:
        data["key"] = include_secret
    return data
