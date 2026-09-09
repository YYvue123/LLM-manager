import os
import tempfile
import unittest
from pathlib import Path

TEMP = tempfile.TemporaryDirectory()
os.environ["LOG_DIR"] = str(Path(TEMP.name) / "logs")
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(Path(TEMP.name) / "deploy.db")
os.environ["SECRET_KEY"] = "test-secret-for-deploy"

from app.services.real_model_env import format_deploy_error


class DeployErrorFormatTests(unittest.TestCase):
    def test_uses_last_runtime_line(self):
        text = (
            "Traceback (most recent call last):\n"
            '  File "deploy_serving.py", line 53, in main\n'
            "RuntimeError: Failed to launch model, detail: Engine core initialization failed. Failed core proc(s): []\n"
        )
        self.assertIn("Engine core initialization failed", format_deploy_error(text))
        self.assertNotIn("Traceback", format_deploy_error(text))

    def test_empty_fallback(self):
        self.assertEqual(format_deploy_error(""), "真实部署失败")
