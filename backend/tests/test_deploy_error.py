import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TEMP = tempfile.TemporaryDirectory()
os.environ["LOG_DIR"] = str(Path(TEMP.name) / "logs")
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(Path(TEMP.name) / "deploy.db")
os.environ["SECRET_KEY"] = "test-secret-for-deploy"

from app.services.real_model_env import (
    _deploy_model_via_runner,
    cleanup_failed_serving,
    format_deploy_error,
)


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


class FailedDeployCleanupTests(unittest.TestCase):
    def test_cleanup_returns_after_terminate_releases_gpu(self):
        with patch("app.services.real_model_env.terminate_serving_uid") as terminate, patch(
            "app.services.training_gpu.wait_gpu_released", return_value=True
        ) as wait, patch("app.services.training_gpu.signal_serving_processes") as signal:
            self.assertTrue(cleanup_failed_serving("tinyllava-qwen2-task-1-run-1", 1))
            terminate.assert_called_once_with("tinyllava-qwen2-task-1-run-1")
            wait.assert_called_once()
            signal.assert_not_called()

    def test_cleanup_kills_serving_processes_if_gpu_stays_busy(self):
        with patch("app.services.real_model_env.terminate_serving_uid"), patch(
            "app.services.training_gpu.wait_gpu_released", side_effect=[False, False, True]
        ), patch("app.services.training_gpu.signal_serving_processes") as signal:
            self.assertTrue(cleanup_failed_serving("uid", 0))
            self.assertEqual(signal.call_count, 2)

    def test_failed_launch_cleans_up_and_explains_release(self):
        error = subprocess.CalledProcessError(1, ["deploy"], stderr="RuntimeError: Engine core initialization failed\n")
        with patch("app.services.real_model_env.load_runner_config", return_value={"server": {}}), patch(
            "app.services.real_model_env.subprocess.run", side_effect=error
        ), patch("app.services.real_model_env.serving_uid_is_loaded", return_value=False), patch(
            "app.services.real_model_env.cleanup_failed_serving", return_value=True
        ) as cleanup:
            with self.assertRaises(RuntimeError) as ctx:
                _deploy_model_via_runner({"model_uid": "tinyllava-qwen2-task-1-run-1", "gpu_idx": 1})
            self.assertIn("Engine core initialization failed", str(ctx.exception))
            self.assertIn("已停止残留进程并释放 GPU", str(ctx.exception))
            cleanup.assert_called_once_with("tinyllava-qwen2-task-1-run-1", 1)

    def test_failed_launch_reports_gpu_still_busy(self):
        error = subprocess.CalledProcessError(1, ["deploy"], stderr="RuntimeError: Engine core initialization failed\n")
        with patch("app.services.real_model_env.load_runner_config", return_value={"server": {}}), patch(
            "app.services.real_model_env.subprocess.run", side_effect=error
        ), patch("app.services.real_model_env.serving_uid_is_loaded", return_value=False), patch(
            "app.services.real_model_env.cleanup_failed_serving", return_value=False
        ):
            with self.assertRaises(RuntimeError) as ctx:
                _deploy_model_via_runner({"model_uid": "tinyllava-qwen2-task-1-run-1", "gpu_idx": 1})
            self.assertIn("GPU 1 仍被占用", str(ctx.exception))

    def test_recovered_launch_skips_cleanup(self):
        error = subprocess.CalledProcessError(1, ["deploy"], stderr="transient\n")
        with patch("app.services.real_model_env.load_runner_config", return_value={"server": {}}), patch(
            "app.services.real_model_env.subprocess.run", side_effect=error
        ), patch("app.services.real_model_env.serving_uid_is_loaded", return_value=True), patch(
            "app.services.real_model_env.cleanup_failed_serving"
        ) as cleanup:
            result = _deploy_model_via_runner({"model_uid": "tinyllava-qwen2-task-1-run-1", "gpu_idx": 1})
            self.assertTrue(result["recovered"])
            cleanup.assert_not_called()
