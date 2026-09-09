import os
import tempfile
import unittest
from pathlib import Path

TEMP = tempfile.TemporaryDirectory()
os.environ["LOG_DIR"] = str(Path(TEMP.name) / "logs")
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(Path(TEMP.name) / "test.db")

from app.main import app  # noqa: E402


class OpenApiDocsTests(unittest.TestCase):
    def test_schema_includes_public_inference_and_tags(self):
        schema = app.openapi()
        paths = schema["paths"]
        self.assertIn("/inference/v1/chat/completions", paths)
        self.assertIn("/inference/v1/models", paths)
        self.assertIn("/api/auth/login", paths)
        description = (schema.get("info") or {}).get("description") or ""
        self.assertIn("INFERENCE_API_KEY", description)
        tag_names = [t["name"] for t in schema.get("tags", [])]
        self.assertEqual(tag_names[0], "公网推理")
        inference = paths["/inference/v1/chat/completions"]["post"]
        self.assertEqual(inference.get("tags"), ["公网推理"])
        self.assertIn("InferenceChatRequest", schema.get("components", {}).get("schemas", {}))
