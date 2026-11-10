import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

TEMP = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///" + (Path(TEMP.name) / "eval-stop.db").as_posix())
os.environ.setdefault("TRAINING_RUNS_ROOT", TEMP.name)

from app.database import async_session, init_db
from app.models.model_evaluation import ModelEvaluation
from app.services.evaluation_runner import (
    load_eval_samples,
    pid_alive,
    recover_orphaned_evaluations,
    run_evaluation,
    terminal_update_from_saved,
)


def _completion(text: str):
    return {"text": text, "latency": 0.01, "tokens": 3}


class ZipDatasetTests(unittest.TestCase):
    def test_zip_uses_train_json_pairs_not_binary_lines(self):
        root = Path(TEMP.name) / "zip-ds"
        root.mkdir(exist_ok=True)
        archive = root / "dummy.zip"
        sample = {
            "id": "s1",
            "conversations": [
                {"from": "human", "value": "1+1等于几？"},
                {"from": "gpt", "value": "2"},
            ],
        }
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("train.json", json.dumps([sample], ensure_ascii=False))
        rows = load_eval_samples(str(archive), {"max_eval_samples": 0})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["instruction"], "1+1等于几？")
        self.assertEqual(rows[0]["output"], "2")


class PartialReportTests(unittest.TestCase):
    def test_saved_predictions_become_metrics(self):
        saved = json.dumps(
            [
                {"input_snippet": "1+1", "reference": "2", "prediction": "2"},
                {"input_snippet": "首都", "reference": "北京", "prediction": "北平"},
            ],
            ensure_ascii=False,
        )
        config = json.dumps({"metrics": ["exact_match", "bleu"]})
        data = terminal_update_from_saved(saved, config, reason="用户终止")
        report = json.loads(data["report"])
        self.assertEqual(data["status"], "cancelled")
        self.assertEqual(report["evaluated_samples"], 2)
        self.assertEqual(report["partial"], True)
        self.assertEqual(report["exact_match"], 0.5)
        self.assertIn("2", data["error_message"])

    def test_missing_predictions_do_not_invent_metrics(self):
        data = terminal_update_from_saved(None, "{}", reason="评估进程已退出")
        report = json.loads(data["report"])
        self.assertEqual(data["status"], "cancelled")
        self.assertEqual(report["evaluated_samples"], 0)
        self.assertNotIn("bleu", report)
        self.assertNotIn("exact_match", report)
        self.assertIn("未写入", data["error_message"])


class CancelMidwayTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_keeps_report_for_finished_samples(self):
        data_path = Path(TEMP.name) / "two.jsonl"
        data_path.write_text(
            "\n".join(
                [
                    json.dumps({"instruction": "1+1等于几？", "output": "2"}, ensure_ascii=False),
                    json.dumps({"instruction": "下一题", "output": "跳过"}, ensure_ascii=False),
                ]
            ),
            encoding="utf-8",
        )
        updates = []
        state = {"done": 0}

        async def cb(_eid, data):
            updates.append(data)

        async def complete(*_args, **_kwargs):
            state["done"] += 1
            return _completion("2")

        async def should_cancel():
            return state["done"] >= 1

        with patch("app.services.eval_inference.complete_platform", new=AsyncMock(side_effect=complete)):
            await run_evaluation(
                9,
                eval_config={"metrics": ["exact_match"], "save_predictions": True, "batch_size": 1},
                dataset_path=str(data_path),
                model_path=None,
                target_type="model",
                db_update_callback=cb,
                inference_target={"serving_name": "tinyllava-eval", "name": "eval-model", "deployed": True},
                should_cancel=should_cancel,
            )
        self.assertEqual(state["done"], 1)
        done = next(u for u in updates if u.get("status") == "cancelled")
        report = json.loads(done["report"])
        self.assertEqual(report["exact_match"], 1.0)
        self.assertEqual(report["evaluated_samples"], 1)
        self.assertTrue(report["partial"])
        self.assertNotIn("completed", [u.get("status") for u in updates])


class OrphanRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await init_db()

    async def test_dead_runner_is_finalized_from_saved_rows(self):
        async with async_session() as db:
            db.add(
                ModelEvaluation(
                    name="orphan",
                    target_type="model",
                    dataset_id=1,
                    status="running",
                    progress=99,
                    eval_config=json.dumps({"metrics": ["exact_match"]}),
                    sample_results=json.dumps(
                        [{"input_snippet": "q", "reference": "2", "prediction": "2"}],
                        ensure_ascii=False,
                    ),
                    runner_pid=None,
                )
            )
            await db.commit()
        self.assertFalse(pid_alive(None))
        count = await recover_orphaned_evaluations()
        self.assertEqual(count, 1)
        async with async_session() as db:
            row = await db.get(ModelEvaluation, 1)
            self.assertEqual(row.status, "cancelled")
            report = json.loads(row.report)
            self.assertEqual(report["evaluated_samples"], 1)
            self.assertEqual(report["exact_match"], 1.0)
