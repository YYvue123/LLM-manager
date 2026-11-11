import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

TEMP = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///" + (Path(TEMP.name) / "cmp-stop.db").as_posix())
os.environ.setdefault("TRAINING_RUNS_ROOT", TEMP.name)

from sqlalchemy import func, select

from app.database import async_session, init_db
from app.models.comparative_eval import EvalOutput, EvalTask
from app.services.comparative_eval_ingest import (
    read_dataset_samples,
    ingest_dataset_into_task,
    recover_orphaned_ingests,
)


class ZipReadTests(unittest.TestCase):
    def test_zip_reads_train_json_not_binary_lines(self):
        archive = Path(TEMP.name) / "train.zip"
        sample = {
            "id": "s1",
            "conversations": [
                {"from": "human", "value": "1+1等于几？"},
                {"from": "gpt", "value": "2"},
            ],
        }
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("train.json", json.dumps([sample], ensure_ascii=False))
        rows = read_dataset_samples(str(archive), 10)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["instruction"], "1+1等于几？")
        self.assertEqual(rows[0]["output"], "2")

    def test_zip_without_train_json_is_empty(self):
        archive = Path(TEMP.name) / "bad.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("note.txt", "not a dataset\nsecond line")
        self.assertEqual(read_dataset_samples(str(archive), 10), [])


class IngestStopTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await init_db()

    async def test_stop_keeps_samples_already_written(self):
        data_path = Path(TEMP.name) / "two.jsonl"
        data_path.write_text(
            "\n".join(
                [
                    json.dumps({"instruction": "第一题", "output": "一"}, ensure_ascii=False),
                    json.dumps({"instruction": "第二题", "output": "二"}, ensure_ascii=False),
                ]
            ),
            encoding="utf-8",
        )
        async with async_session() as db:
            db.add(
                EvalTask(
                    id="cmp-stop",
                    name="stop",
                    status="ingesting",
                    model_names_json='["baseline","finetuned"]',
                )
            )
            await db.commit()
            checks = {"n": 0}

            async def should_stop():
                checks["n"] += 1
                return checks["n"] > 1

            result = await ingest_dataset_into_task(
                db,
                task_id="cmp-stop",
                file_path=str(data_path),
                ingest={"max_samples": 10, "run_mock_inference": True},
                run_mock_inference=True,
                should_stop=should_stop,
            )
        self.assertTrue(result["stopped"])
        self.assertEqual(result["inferred_count"], 1)
        async with async_session() as db:
            n_out = (
                await db.execute(select(func.count()).select_from(EvalOutput))
            ).scalar_one()
            self.assertEqual(n_out, 2)
            task = await db.get(EvalTask, "cmp-stop")
            task.status = "ready"
            await db.commit()

    async def test_dead_ingest_is_marked_failed(self):
        async with async_session() as db:
            db.add(EvalTask(id="cmp-dead", name="dead", status="ingesting", runner_pid=None))
            db.add(EvalTask(id="cmp-live", name="live", status="ingesting", runner_pid=os.getpid()))
            await db.commit()
        count = await recover_orphaned_ingests()
        self.assertEqual(count, 1)
        async with async_session() as db:
            dead = await db.get(EvalTask, "cmp-dead")
            live = await db.get(EvalTask, "cmp-live")
            self.assertEqual(dead.status, "failed")
            self.assertIn("已退出", dead.status_message or "")
            self.assertEqual(live.status, "ingesting")
