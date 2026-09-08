import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

TEMP = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///" + (Path(TEMP.name) / "eval.db").as_posix())
os.environ.setdefault("TRAINING_RUNS_ROOT", TEMP.name)

from app.database import init_db, async_session
from app.models import Dataset, FinetunedModel, RemoteLlmConfig
from app.models.comparative_eval import EvalTask, EvalOutput, EvalHumanReview
from app.services.comparative_eval_ingest import ingest_dataset_into_task
from app.services.comparative_eval_service import recompute_summary
from app.services.eval_inference import resolve_task_inference_plan
from app.services.evaluation_runner import run_evaluation


def _completion(text: str, tokens: int = 12):
    return {"text": text, "latency": 0.05, "tokens": tokens}


class RealEvalRunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_model_eval_uses_platform_completion(self):
        data_path = Path(TEMP.name) / "eval.jsonl"
        data_path.write_text(
            json.dumps({"instruction": "1+1等于几？", "output": "2"}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        updates = []

        async def cb(_eid, data):
            updates.append(data)

        with patch(
            "app.services.eval_inference.complete_platform",
            new=AsyncMock(return_value=_completion("2")),
        ) as mocked:
            await run_evaluation(
                1,
                eval_config={"max_eval_samples": 1, "metrics": ["exact_match", "bleu"]},
                dataset_path=str(data_path),
                model_path=None,
                target_type="model",
                db_update_callback=cb,
                inference_target={"serving_name": "tinyllava-eval", "name": "eval-model", "deployed": True},
            )
        self.assertEqual(mocked.await_count, 1)
        done = next(u for u in updates if u.get("status") == "completed")
        report = json.loads(done["report"])
        self.assertEqual(report["inference_mode"], "real")
        self.assertEqual(report["exact_match"], 1.0)
        samples = json.loads(done["sample_results"])
        self.assertEqual(samples[0]["prediction"], "2")


class ComparativeRealIngestTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await init_db()

    async def _seed(self, db, *, deployed=True, suffix=""):
        ds_path = Path(TEMP.name) / f"cmp{suffix}.jsonl"
        ds_path.write_text(
            json.dumps({"instruction": "首都是哪？", "output": "北京"}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        ds = Dataset(name=f"eval-ds{suffix}", file_path=str(ds_path), sample_count=1)
        db.add(ds)
        model = FinetunedModel(
            name=f"ft-eval{suffix}",
            version="v1.0",
            deployed=1 if deployed else 0,
            serving_name="tinyllava-eval",
        )
        db.add(model)
        remote = RemoteLlmConfig(
            name=f"gpt-eval{suffix}",
            base_url="https://example.invalid/v1",
            api_key="k",
            model="gpt-4o",
        )
        db.add(remote)
        await db.flush()
        task = EvalTask(
            id=f"eval-real-{suffix or '001'}",
            name="real ingest",
            dataset_id=ds.id,
            finetuned_model_id=model.id,
            remote_llm_config_id=remote.id,
            ingest_config_json="{}",
        )
        db.add(task)
        await db.commit()
        return ds, model, remote, task

    async def test_plan_requires_deployed_finetuned(self):
        async with async_session() as db:
            _ds, _model, _remote, task = await self._seed(db, deployed=False, suffix="-undeployed")
            plan = await resolve_task_inference_plan(db, task)
            self.assertTrue(plan["use_real"])
            self.assertIn("未部署", plan["error"])

    async def test_real_dual_inference_and_human_review(self):
        async with async_session() as db:
            ds, _model, _remote, task = await self._seed(db, deployed=True, suffix="-real")
            with patch(
                "app.services.eval_inference.complete_platform",
                new=AsyncMock(return_value=_completion("北京")),
            ) as plat, patch(
                "app.services.eval_inference.complete_remote",
                new=AsyncMock(return_value=_completion("北平")),
            ) as remote:
                result = await ingest_dataset_into_task(
                    db,
                    task_id=task.id,
                    file_path=ds.file_path,
                    ingest={"max_samples": 1, "prompt_field": "instruction", "target_field": "output"},
                    run_mock_inference=True,
                    dataset_id=ds.id,
                )
                await db.commit()
            self.assertTrue(result["ok"])
            self.assertEqual(result["inference_mode"], "real")
            self.assertEqual(plat.await_count, 1)
            self.assertEqual(remote.await_count, 1)

            from sqlalchemy import select

            outs = list((await db.execute(select(EvalOutput))).scalars().all())
            texts = {o.model_name: json.loads(o.output_json)["text"] for o in outs}
            self.assertEqual(texts["finetuned"], "北京")
            self.assertEqual(texts["baseline"], "北平")

            hr = EvalHumanReview(
                id="hr-1",
                sample_id=f"{task.id}-ds-00001",
                reviewer="unit",
                preferred_model="finetuned",
                score=5,
                error_type="none",
                comment="真实输出可评",
            )
            db.add(hr)
            await db.flush()
            await recompute_summary(db, task.id)
            await db.commit()
            stored = await db.get(EvalHumanReview, "hr-1")
            self.assertEqual(stored.preferred_model, "finetuned")
            self.assertEqual(stored.score, 5)
