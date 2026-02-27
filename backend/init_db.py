"""初始化数据库、默认用户、示例基础模型"""
import asyncio
from sqlalchemy import select
from app.database import init_db, async_session
from app.models import User, BaseModel
from app.utils.auth import get_password_hash

async def main():
    await init_db()
    async with async_session() as db:
        r = await db.execute(select(User).where(User.username == "admin"))
        if not r.scalar_one_or_none():
            u = User(username="admin", password_hash=get_password_hash("admin123"))
            db.add(u)
            await db.commit()
            print("已创建默认用户: admin / admin123")
        else:
            print("用户 admin 已存在")

        # 预置基础模型
        r = await db.execute(select(BaseModel).limit(1))
        if not r.scalar_one_or_none():
            for item in [
                {"name": "Qwen2-7B", "source_path": "Qwen/Qwen2-7B", "version": "v1.0", "size_gb": 14, "description": "通义千问2 7B"},
                {"name": "LLaMA-3-8B", "source_path": "meta-llama/Llama-3.2-8B", "version": "v1.0", "size_gb": 16, "description": "Llama 3.2 8B"},
                {"name": "ChatGLM3-6B", "source_path": "THUDM/chatglm3-6b", "version": "v1.0", "size_gb": 12, "description": "ChatGLM3 6B"},
            ]:
                db.add(BaseModel(**item))
            await db.commit()
            print("已创建示例基础模型: Qwen2-7B, LLaMA-3-8B, ChatGLM3-6B")
        else:
            print("基础模型已存在，跳过预置")

if __name__ == "__main__":
    asyncio.run(main())
