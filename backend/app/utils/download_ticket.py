from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

from app.config import settings


def create_download_ticket(username: str, purpose: str, **claims) -> str:
    payload = {
        "sub": username,
        "purpose": purpose,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        **claims,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def verify_download_ticket(ticket: str, purpose: str, **claims) -> str | None:
    try:
        payload = jwt.decode(ticket, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None
    if payload.get("purpose") != purpose:
        return None
    if any(payload.get(key) != value for key, value in claims.items()):
        return None
    username = payload.get("sub")
    return username if isinstance(username, str) and username else None
