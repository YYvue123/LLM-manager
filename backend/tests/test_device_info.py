import os
import tempfile
import unittest
from pathlib import Path

TEMP = tempfile.TemporaryDirectory()
os.environ["LOG_DIR"] = str(Path(TEMP.name) / "logs")
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(Path(TEMP.name) / "gpu.db")
os.environ["SECRET_KEY"] = "test-secret-for-gpu"

from app.services.device_info import _parse_nvidia_smi_csv, normalize_gpu_memory


class GpuMemoryTests(unittest.TestCase):
    def test_percent_from_mib_pair(self):
        gpu = normalize_gpu_memory({"memory_used_mb": 17385, "memory_total_mb": 24564})
        self.assertEqual(gpu["memory_percent"], 71)
        self.assertEqual(gpu["memory_used_mb"], 17385)
        self.assertEqual(gpu["memory_total_mb"], 24564)

    def test_total_in_gb_used_in_mib(self):
        gpu = normalize_gpu_memory({"memory_used_mb": 17385, "memory_total_mb": 24, "memory_free_mb": 7})
        self.assertEqual(gpu["memory_total_mb"], 24576.0)
        self.assertEqual(gpu["memory_percent"], 71)

    def test_csv_nounits(self):
        rows = _parse_nvidia_smi_csv("0, NVIDIA GeForce RTX 4090, 24564, 17385, 7179, 0, 45, 70.12")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["memory_used_mb"], 17385)
        self.assertEqual(rows[0]["memory_total_mb"], 24564)
        self.assertEqual(rows[0]["memory_percent"], 71)

    def test_csv_with_units(self):
        rows = _parse_nvidia_smi_csv(
            "0, NVIDIA GeForce RTX 4090, 24564 MiB, 17385 MiB, 7179 MiB, 0 %, 45, 70.12 W"
        )
        self.assertEqual(rows[0]["memory_percent"], 71)
