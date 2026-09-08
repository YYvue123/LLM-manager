import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
import zipfile

# Isolate both database and filesystem before app imports.
TEMP = tempfile.TemporaryDirectory(dir='/data/HxProject/training/platform/tmp')
os.environ['DATABASE_URL'] = 'sqlite+aiosqlite:///' + str(Path(TEMP.name)/'test.db')
os.environ['TRAINING_RUNS_ROOT'] = TEMP.name
from app.services.tinyllava_runner import validate_config, DEFAULTS, latest_run, request_stop, retry
from app.services.tinyllava_data import inspect_zip
from app.services.training_gpu import gpu_lease
from app.database import init_db, async_session
from app.models import Task, TrainingRun

class DatasetValidation(unittest.TestCase):
    def archive(self, changes=None, entries=None):
        path=Path(TEMP.name)/'input.zip'
        sample={'id':'one','image':'images/one.png','conversations':[
            {'from':'human','value':'<image> Describe.'},{'from':'gpt','value':'Example.'}]}
        sample.update(changes or {})
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('train.json',json.dumps([sample]))
            z.writestr('images/one.png',b'image validation is performed by training process')
            for name in entries or []:
                z.writestr(name,'bad')
        return path
    def test_valid_manifest(self):
        self.assertEqual(len(inspect_zip(self.archive())),1)
    def test_traversal(self):
        for bad in ('../escape','/absolute','images\\escape','C:/escape'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                inspect_zip(self.archive(entries=[bad]))
    def test_missing_image_and_roles(self):
        with self.assertRaises(ValueError): inspect_zip(self.archive({'image':'images/missing.png'}))
        with self.assertRaises(ValueError): inspect_zip(self.archive({'conversations':[{'from':'gpt','value':'x'}]}))
    def test_config_rejects_unsupported_and_nonfinite(self):
        self.assertEqual(validate_config({}),DEFAULTS)
        for raw in ({'quantization_bits':4},{'learning_rate':float('nan')},
                    {'eval_strategy':'steps'},{'per_device_train_batch_size':4},
                    {'max_steps':0},{'seed':1.5},{'arbitrary_shell':'bad'}):
            with self.subTest(raw=raw), self.assertRaises(ValueError): validate_config(raw)
    def test_gpu_lock_conflict(self):
        with gpu_lease(0):
            with self.assertRaises(RuntimeError):
                with gpu_lease(0): pass
        with gpu_lease(0): pass

class DurableState(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await init_db()
    async def test_pending_cancel_retry_preserves_attempt(self):
        async with async_session() as db:
            task=Task(name='state test',dataset_id=1,status='pending')
            db.add(task); await db.flush()
            run=TrainingRun(task_id=task.id,attempt=1,status='pending',config_json='{}',output_path='/old')
            db.add(run); await db.commit()
            await request_stop(db,task,run)
            self.assertEqual(run.status,'cancelled')
            await retry(db,task,run)
            new=await latest_run(db,task.id)
            self.assertEqual(new.attempt,2)
            self.assertNotEqual(new.output_path,run.output_path)
            self.assertEqual(run.status,'cancelled')
            self.assertEqual(task.status,'pending')
    async def test_cancel_does_not_overwrite_completed_run(self):
        from fastapi import HTTPException
        from sqlalchemy import update
        async with async_session() as stale:
            task=Task(name='cancel race',dataset_id=1,status='running')
            stale.add(task); await stale.flush()
            run=TrainingRun(task_id=task.id,attempt=1,status='running',config_json='{}')
            stale.add(run); await stale.commit()
            async with async_session() as other:
                await other.execute(update(TrainingRun).where(TrainingRun.id==run.id).values(status='completed'))
                await other.execute(update(Task).where(Task.id==task.id).values(status='completed'))
                await other.commit()
            with self.assertRaises(HTTPException) as error:
                await request_stop(stale,task,run)
            self.assertEqual(error.exception.status_code,400)
            await stale.refresh(task)
            self.assertEqual(task.status,'completed')

    async def test_unique_attempt_constraint(self):
        from sqlalchemy.exc import IntegrityError
        async with async_session() as db:
            db.add_all([TrainingRun(task_id=999,attempt=1,config_json='{}'),
                        TrainingRun(task_id=999,attempt=1,config_json='{}')])
            with self.assertRaises(IntegrityError): await db.commit()
            await db.rollback()

if __name__=='__main__': unittest.main()
