import unittest
from unittest.mock import AsyncMock, patch

from test_tinyllava_training import TEMP
from app.database import init_db, async_session
from app.models import Dataset, FinetunedModel, Task, User
from app.services.dataset_lineage import build_lineage_graph, resolve_parent_and_version
from app.services.task_status import parse_task_status_filter, ACTIVE_TASK_STATUSES


class TaskStatusFilterTests(unittest.TestCase):
    def test_active_matches_workbench_statuses(self):
        self.assertEqual(parse_task_status_filter("active"), list(ACTIVE_TASK_STATUSES))
        self.assertEqual(parse_task_status_filter("running"), ["running"])
        self.assertEqual(
            parse_task_status_filter("pending,preparing,running"),
            ["pending", "preparing", "running"],
        )
        self.assertEqual(parse_task_status_filter(""), [])


class DashboardScopeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.assertTrue(TEMP.name)
        await init_db()

    async def test_own_scope_hides_other_users_tasks_and_models(self):
        from app.api.dashboard import get_stats, get_workbench

        async with async_session() as db:
            user = User(username="scope-researcher", password_hash="unused")
            db.add(user)
            await db.flush()
            uid = user.id
            db.add_all([
                Task(name="mine-fail", status="failed", dataset_id=1, created_by=uid, error_message="my-error"),
                Task(name="other-fail", status="failed", dataset_id=1, created_by=uid + 99, error_message="other-secret"),
                Task(name="mine-run", status="preparing", dataset_id=1, created_by=uid),
                Task(name="other-run", status="running", dataset_id=1, created_by=uid + 99),
                FinetunedModel(name="mine-model", created_by=uid, deployed=0),
                FinetunedModel(name="other-model", created_by=uid + 99, deployed=0),
            ])
            await db.commit()
            with patch("app.api.dashboard.get_user_data_scope", AsyncMock(return_value="own")):
                stats = await get_stats(db=db, current=user)
                workbench = await get_workbench(db=db, current=user)
            self.assertEqual(stats["failed_tasks"], 1)
            self.assertEqual(stats["running_tasks"], 1)
            self.assertEqual(stats["undeployed_models"], 1)
            failed_names = [t["name"] for t in workbench["failed_tasks"]]
            running_names = [t["name"] for t in workbench["running_tasks"]]
            model_names = [m["name"] for m in workbench["pending_deploy_models"]]
            self.assertEqual(failed_names, ["mine-fail"])
            self.assertEqual(running_names, ["mine-run"])
            self.assertEqual(model_names, ["mine-model"])
            self.assertNotIn("other-secret", str(workbench))
            await db.delete(user)
            await db.commit()


class DatasetLineageScopeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await init_db()

    async def test_same_name_and_parent_stay_in_visible_scope(self):
        async with async_session() as db:
            mine = Dataset(name="shared", file_path="/tmp/mine.jsonl", created_by=12, version="v1.0")
            db.add(mine)
            await db.flush()
            other = Dataset(name="shared", file_path="/tmp/other.jsonl", created_by=99, version="v9.0")
            db.add(other)
            await db.commit()
            parent_id, version, _ = await resolve_parent_and_version(
                db, name="shared", parent_id=None, version=None, current_user_id=12, scope="own"
            )
            self.assertEqual(parent_id, mine.id)
            self.assertEqual(version, "v1.1")
            with self.assertRaises(ValueError):
                await resolve_parent_and_version(
                    db, name="x", parent_id=other.id, version=None, current_user_id=12, scope="own"
                )

    async def test_lineage_graph_omits_other_users_versions_and_tasks(self):
        async with async_session() as db:
            hidden = Dataset(name="root", file_path="/tmp/root.jsonl", created_by=99, version="v1.0")
            db.add(hidden)
            await db.flush()
            current = Dataset(
                name="leaf", file_path="/tmp/leaf.jsonl", created_by=12, version="v1.1", parent_id=hidden.id
            )
            db.add(current)
            await db.flush()
            own_child = Dataset(name="leaf", file_path="/tmp/c1.jsonl", created_by=12, parent_id=current.id)
            other_child = Dataset(name="leaf", file_path="/tmp/c2.jsonl", created_by=99, parent_id=current.id)
            db.add_all([
                own_child,
                other_child,
                Task(name="my-task", dataset_id=current.id, created_by=12),
                Task(name="secret-task", dataset_id=current.id, created_by=99),
            ])
            await db.commit()
            graph = await build_lineage_graph(db, current, current_user_id=12, scope="own")
            self.assertEqual(graph["ancestors"], [])
            self.assertEqual([c["id"] for c in graph["children"]], [own_child.id])
            self.assertEqual([t["name"] for t in graph["used_by_tasks"]], ["my-task"])
