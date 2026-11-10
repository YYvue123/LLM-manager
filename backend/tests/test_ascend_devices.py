import json
import unittest
from functools import partial
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from app.services.ascend_device import ascend_device_idle, parse_ascend_inventory
from app.services.device_info import get_local_device_info
from app.services.training_gpu import GpuBusyError, ascend_runtime_indexes


INVENTORY = """
| NPU Name | Health       | Power(W) Temp(C) Hugepages-Usage(page)       |
| Chip Phy-ID | Bus-Id    | AICore(%) Memory-Usage(MB) HBM-Usage(MB)    |
| 8 910B2C | OK          | 76.2  38  0 / 0                            |
| 0 3     | 0000:3d:00.0 | 0    0 / 0    3400 / 65536                  |
| 7 910B2C | OK          | 82.3  45  0 / 0                            |
| 0 2     | 0000:4a:00.0 | 0    0 / 0    8500 / 65536                  |
| NPU Chip | Process id | Process name | Process memory(MB) | Process id in container |
| 7 0      | 1234       | python       | 5100               | 37                      |
| No running processes found in NPU 8                                                 |
"""
MAPPING = """
NPU ID        Chip ID       Chip Logic ID      Chip Name
7             0             2                  910B2C
8             0             4                  910B2C
"""


class AscendInventoryTests(unittest.TestCase):
    def test_maps_physical_card_and_chip_to_runtime_id(self):
        busy, idle = parse_ascend_inventory(INVENTORY, MAPPING)
        self.assertEqual((busy["index"], busy["card_id"], busy["runtime_index"]), (0, 7, 2))
        self.assertEqual((idle["index"], idle["card_id"], idle["runtime_index"]), (1, 8, 4))
        self.assertEqual(busy["processes"], [{"pid": 1234, "name": "python", "memory_used_mb": 5100}])
        self.assertEqual(idle["memory_total_mb"], 65536)
        self.assertFalse(ascend_device_idle(busy))
        self.assertTrue(ascend_device_idle(idle))

    def test_incomplete_mapping_cannot_produce_shifted_slots(self):
        with self.assertRaises(ValueError):
            parse_ascend_inventory(INVENTORY, MAPPING + "9 0 6 910B2C\n")

    def test_unknown_process_status_cannot_allocate_card(self):
        devices = parse_ascend_inventory(INVENTORY.replace("No running processes found in NPU 8", ""), MAPPING)
        self.assertFalse(ascend_device_idle(devices[1]))

    def test_binding_uses_runtime_id_and_rejects_occupied_card(self):
        with patch("app.services.ascend_device.read_ascend_devices", return_value=parse_ascend_inventory(INVENTORY, MAPPING)):
            self.assertEqual(ascend_runtime_indexes([1]), [4])
            with self.assertRaises(GpuBusyError):
                ascend_runtime_indexes([0])
            with self.assertRaises(GpuBusyError):
                ascend_runtime_indexes([1], {"1": 2})


class MixedVendorTests(unittest.IsolatedAsyncioTestCase):
    async def test_monitoring_and_occupancy_keep_vendor_indexes_separate(self):
        from app.api.compute_nodes import _overlay_local_hardware_occupancy

        nvidia = {"vendor": "nvidia", "available": True, "gpus": [{"index": 0, "memory_used_mb": 0}]}
        ascend = {"vendor": "ascend", "available": True, "gpus": parse_ascend_inventory(INVENTORY, MAPPING)}
        with patch("app.services.device_info.get_local_device_groups", AsyncMock(return_value=[nvidia, ascend])):
            result = await get_local_device_info()
        self.assertEqual([(gpu["vendor"], gpu["index"]) for gpu in result["gpus"]],
                         [("nvidia", 0), ("ascend", 0), ("ascend", 1)])
        nodes = {1: SimpleNamespace(id=1, host="localhost", vendor="nvidia", device_count=1),
                 2: SimpleNamespace(id=2, host="localhost", vendor="ascend", device_count=2)}
        usage = {1: {}, 2: {}}
        with patch("app.api.compute_nodes.get_local_device_groups", AsyncMock(return_value=[nvidia, ascend])):
            await _overlay_local_hardware_occupancy(usage, nodes)
        self.assertEqual(usage[1]["gpu_assignments"], {})
        self.assertEqual(usage[2]["gpu_assignments"][0][0]["id"], 1234)
        self.assertNotIn(1, usage[2]["gpu_assignments"])

    async def test_sync_keeps_existing_nvidia_node_when_adding_ascend(self):
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from app.api.compute_nodes import sync_real_compute_nodes
        from app.models import ComputeNode

        engine = create_async_engine("sqlite+aiosqlite://")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(ComputeNode.__table__.create)
            async with AsyncSession(engine, expire_on_commit=False) as db:
                original = ComputeNode(name="original", host="localhost", vendor="nvidia")
                db.add(original)
                await db.commit()
                discovered = [
                    dict(name=vendor, host="localhost", vendor=vendor, port=10003,
                         device_count=count, labels=[], status="online", capacity={})
                    for vendor, count in (("nvidia", 1), ("ascend", 2))
                ]
                with patch("app.api.compute_nodes.discover_local_node", AsyncMock(return_value=discovered)):
                    result = await sync_real_compute_nodes(db, None)
                    await sync_real_compute_nodes(db, None)
                nodes = {node.vendor: node for node in (await db.scalars(select(ComputeNode))).all()}
                self.assertEqual(result["device_count"], 3)
                self.assertEqual(nodes["nvidia"].id, original.id)
                self.assertEqual(nodes["ascend"].device_count, 2)
        finally:
            await engine.dispose()


class WorkerServingTests(unittest.TestCase):
    def test_existing_nvidia_install_uses_legacy_runner(self):
        from app.config import settings
        from app.services.real_model_env import deploy_model_via_runner

        config = {"model_uid": "model-a", "gpu_idx": 0}
        with patch.multiple(settings, NVIDIA_XINFERENCE_WORKER="", TRAINING_BACKEND="simulated"), patch(
            "app.services.real_model_env._deploy_model_via_runner", return_value={"endpoint": "legacy"},
        ) as runner:
            self.assertEqual(deploy_model_via_runner(config), {"endpoint": "legacy"})
        runner.assert_called_once_with(config)

    def test_launch_and_stop_use_configured_worker_and_runtime_index(self):
        from app.services.worker_serving import launch_worker_model, stop_worker_model

        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(200, json={"data": []})

        client = partial(httpx.Client, transport=httpx.MockTransport(respond))
        config = {"model_name": "test", "model_uid": "model-a", "size_in_billions": "0_5"}
        with patch("app.services.worker_serving.xinference_endpoint", return_value="http://localhost:10003"), patch(
            "app.services.worker_serving.httpx.Client", client,
        ):
            launch_worker_model(config, "127.0.0.1:9978", 4)
            stop_worker_model("model-a")
        launch = requests[1]
        payload = json.loads(launch.content)
        self.assertEqual((payload["worker_ip"], payload["gpu_idx"]), ("127.0.0.1:9978", [4]))
        self.assertEqual(launch.url.params["wait_ready"], "true")
        self.assertEqual((requests[-1].method, requests[-1].url.path), ("DELETE", "/v1/models/model-a"))
