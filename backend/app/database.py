from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.config import settings

engine = create_async_engine(settings.DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

async def init_db():
    from sqlalchemy import text
    from app.models import User, Dataset, Task, BaseModel, FinetunedModel  # noqa: F401
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for col, sql in [
            ("phone", "ALTER TABLE users ADD COLUMN phone VARCHAR(20) DEFAULT ''"),
            ("email", "ALTER TABLE users ADD COLUMN email VARCHAR(255) DEFAULT ''"),
            ("role", "ALTER TABLE users ADD COLUMN role VARCHAR(20) DEFAULT 'user'"),
            ("updated_at", "ALTER TABLE users ADD COLUMN updated_at DATETIME"),
        ]:
            try:
                r = await conn.execute(text("PRAGMA table_info(users)"))
                cols = [row[1] for row in r.fetchall()]
                if col not in cols:
                    await conn.execute(text(sql))
            except Exception:
                pass


async def seed_db():
    """创建默认用户和基础模型（若不存在）"""
    from sqlalchemy import select
    from app.models import User, BaseModel
    from app.utils.auth import get_password_hash

    async with async_session() as db:
        r = await db.execute(select(User).where(User.username == "admin"))
        admin = r.scalar_one_or_none()
        if not admin:
            db.add(User(
                username="admin",
                password_hash=get_password_hash("admin123"),
                role="admin",
                email="admin@example.com"
            ))
            await db.commit()
        elif getattr(admin, "role", None) != "admin":
            admin.role = "admin"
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
