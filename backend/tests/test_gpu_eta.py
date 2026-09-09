import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

TEMP = tempfile.TemporaryDirectory()
os.environ["LOG_DIR"] = str(Path(TEMP.name) / "logs")
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(Path(TEMP.name) / "eta.db")

from app.services.gpu_eta import estimate_model_release, estimate_task_release
from app.services.dataset_lineage import bump_version


class GpuEtaTests(unittest.TestCase):
    def test_running_uses_progress(self):
        now = datetime(2026, 9, 9, 12, 0, 0)
        started = now - timedelta(minutes=10)
        result = estimate_task_release(
            now=now, status="running", progress=50, started_at=started, training_config={}
        )
        self.assertIn("分钟", result["eta_label"])
        self.assertTrue(result["eta_at"])

    def test_pending_uses_plan(self):
        result = estimate_task_release(
            status="pending",
            progress=0,
            started_at=None,
            training_config={"epochs": 1, "batch_size": 4, "grad_accum": 1, "sample_count": 8, "model_size_gb": 1},
        )
        self.assertIn("排队", result["eta_label"])

    def test_model_until_undeploy(self):
        result = estimate_model_release()
        self.assertEqual(result["eta_label"], "占用至停止部署")


class DatasetVersionTests(unittest.TestCase):
    def test_bump(self):
        self.assertEqual(bump_version("v1.0"), "v1.1")
        self.assertEqual(bump_version("2"), "v2.1")
