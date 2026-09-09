import os
import tempfile
import unittest
from pathlib import Path

TEMP = tempfile.TemporaryDirectory()
os.environ["LOG_DIR"] = str(Path(TEMP.name) / "logs")
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(Path(TEMP.name) / "occ.db")

from app.services.gpu_occupancy import pick_free_gpu_indexes, resolve_gpu_indexes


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
