import os
import tempfile
import unittest
from pathlib import Path

TEMP = tempfile.TemporaryDirectory()
os.environ["LOG_DIR"] = str(Path(TEMP.name) / "logs")
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(Path(TEMP.name) / "keys.db")
os.environ["SECRET_KEY"] = "test-secret-for-keys"

from app.database import init_db, async_session
from app.models import User
from app.services.inference_keys import (
    create_key,
    get_or_create_active_key,
    resolve_inference_caller,
    revoke_key,
)


class InferenceKeyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await init_db()

    async def test_user_key_roundtrip_rejects_platform_key(self):
        async with async_session() as db:
            user = User(username="key-user", password_hash="x")
            db.add(user)
            await db.commit()
            await db.refresh(user)
            row, raw = await create_key(db, user.id, "default")
            self.assertTrue(raw.startswith(f"llm-u{user.id}-"))
            uid, via = await resolve_inference_caller(db, raw)
            self.assertEqual(via, "user")
            self.assertEqual(uid, user.id)
            self.assertTrue(await revoke_key(db, user.id, row.id))
            uid2, via2 = await resolve_inference_caller(db, raw)
            self.assertEqual(via2, "")
            uid_p, via_platform = await resolve_inference_caller(db, "platform-shared-key")
            self.assertEqual(via_platform, "")
            self.assertIsNone(uid_p)
            again, raw2 = await get_or_create_active_key(db, user.id)
            self.assertNotEqual(raw2, raw)
            self.assertTrue(again.key_prefix)

    def test_inference_proxy_imports_asyncio(self):
        from app.api import inference_proxy
        self.assertTrue(hasattr(inference_proxy, "asyncio"))
