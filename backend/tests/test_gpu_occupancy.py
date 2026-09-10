import os
import tempfile
import unittest
from pathlib import Path

TEMP = tempfile.TemporaryDirectory()
os.environ["LOG_DIR"] = str(Path(TEMP.name) / "logs")
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(Path(TEMP.name) / "occ.db")
os.environ["SECRET_KEY"] = "test-secret-for-occupancy"

from app.services.gpu_occupancy import (
    hardware_busy_assignments,
    merge_hardware_assignments,
    pick_free_gpu_indexes,
    resolve_gpu_indexes,
)
from app.api.compute_nodes import _summary_from_usage


class GpuOccupancyTests(unittest.IsolatedAsyncioTestCase):
    def test_pick_skips_used_cards(self):
        self.assertEqual(pick_free_gpu_indexes(4, {0, 2}, 2), [1, 3])
        self.assertEqual(pick_free_gpu_indexes(2, {0, 1}, 1), [])

    def test_resolve_keeps_explicit_indexes(self):
        self.assertEqual(
            resolve_gpu_indexes([1], count=1, device_count=2, used={0}),
            [1],
        )

    def test_resolve_uses_preferred_then_free(self):
        self.assertEqual(
            resolve_gpu_indexes([], count=1, device_count=2, used=set(), preferred=0),
            [0],
        )
        self.assertEqual(
            resolve_gpu_indexes([], count=1, device_count=2, used={0}, preferred=0),
            [1],
        )

    def test_hardware_assignments_mark_compute_apps(self):
        extra = hardware_busy_assignments(
            [{"index": 1, "memory_used_mb": 17372, "processes": [{"pid": 1935981, "name": "VLLM::EngineCore", "memory_used_mb": 17372}]}],
            2,
        )
        self.assertEqual(extra[1][0]["type"], "process")
        self.assertEqual(extra[1][0]["name"], "VLLM::EngineCore")
        usage = merge_hardware_assignments({"gpu_assignments": {}}, extra)
        summary = _summary_from_usage(2, usage)
        self.assertEqual(summary["gpu_used_indexes"], [1])

    def test_idle_memory_is_not_marked_busy(self):
        extra = hardware_busy_assignments(
            [{"index": 0, "memory_used_mb": 12, "processes": []}],
            2,
        )
        self.assertEqual(extra, {})
        summary = _summary_from_usage(2, {"tasks": [], "models": [], "gpu_assignments": {}})
        self.assertEqual(summary["gpu_used_indexes"], [])

    def test_high_memory_without_listed_apps_is_busy(self):
        extra = hardware_busy_assignments(
            [{"index": 0, "memory_used_mb": 1024, "processes": []}],
            1,
        )
        self.assertIn("显存占用", extra[0][0]["name"])
        self.assertEqual(_summary_from_usage(1, merge_hardware_assignments({"gpu_assignments": {}}, extra))["gpu_used_indexes"], [0])

    def test_hardware_does_not_duplicate_known_model_occupancy(self):
        extra = hardware_busy_assignments(
            [{"index": 0, "memory_used_mb": 8000, "processes": [{"pid": 7, "name": "VLLM::EngineCore"}]}],
            1,
        )
        usage = merge_hardware_assignments(
            {"gpu_assignments": {0: [{"type": "model", "id": 3, "name": "demo"}]}},
            extra,
        )
        self.assertEqual(usage["gpu_assignments"][0][0]["type"], "model")
        self.assertEqual(len(usage["gpu_assignments"][0]), 1)

    def test_occupied_indexes_and_stats(self):
        from app.services.gpu_occupancy import hardware_gpu_stats, occupied_gpu_indexes
        self.assertEqual(occupied_gpu_indexes([0, 1], {0, 1}), [0, 1])
        self.assertEqual(occupied_gpu_indexes([1], {0}), [])
        stats = hardware_gpu_stats([{"index": 0, "memory_used_mb": 17385, "memory_total_mb": 24564, "memory_percent": 71}])
        self.assertEqual(stats[0]["memory_used_mb"], 17385)
