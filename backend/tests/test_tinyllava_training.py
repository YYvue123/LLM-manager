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
from app.services.tinyllava_data import inspect_zip, inspect_dataset, normalize_unpacked_dataset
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
    def test_llava_relative_image_is_resolved_under_images(self):
        path=Path(TEMP.name)/'llava.zip'
        sample={'id':'000000033471','image':'coco/train2017/000000033471.jpg','conversations':[
            {'from':'human','value':'<image>\nWhat color?'},{'from':'gpt','value':'White and red.'}]}
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('train.json',json.dumps([sample]))
            z.writestr('images/coco/train2017/000000033471.jpg',b'jpeg-bytes')
        samples=inspect_zip(path)
        self.assertEqual(samples[0]['image'],'images/coco/train2017/000000033471.jpg')
        dest=Path(TEMP.name)/'llava-unpacked'
        inspect_zip(path,dest)
        saved=json.loads((dest/'train.json').read_text())
        self.assertEqual(saved[0]['image'],'images/coco/train2017/000000033471.jpg')
        self.assertTrue((dest/'images/coco/train2017/000000033471.jpg').is_file())
    def test_image_basename_match_inside_images(self):
        path=Path(TEMP.name)/'basename.zip'
        sample={'id':'000000033471','image':'coco/train2017/000000033471.jpg','conversations':[
            {'from':'human','value':'<image>\nWhat color?'},{'from':'gpt','value':'White and red.'}]}
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('train.json',json.dumps([sample]))
            z.writestr('images/000000033471.jpg',b'jpeg-bytes')
        self.assertEqual(inspect_zip(path)[0]['image'],'images/000000033471.jpg')
    def test_unpacked_dataset_rewrites_llava_image_paths(self):
        root=Path(TEMP.name)/'unpacked-llava'
        image=root/'images/coco/train2017/000000033471.jpg'
        image.parent.mkdir(parents=True)
        image.write_bytes(b'jpeg-bytes')
        sample={'id':'000000033471','image':'coco/train2017/000000033471.jpg','conversations':[
            {'from':'human','value':'<image>\nWhat color?'},{'from':'gpt','value':'White and red.'}]}
        (root/'train.json').write_text(json.dumps([sample]))
        samples=normalize_unpacked_dataset(root)
        self.assertEqual(samples[0]['image'],'images/coco/train2017/000000033471.jpg')
        self.assertEqual(json.loads((root/'train.json').read_text())[0]['image'],'images/coco/train2017/000000033471.jpg')
    def test_ambiguous_image_basename_is_rejected(self):
        path=Path(TEMP.name)/'ambiguous.zip'
        sample={'id':'000000033471','image':'coco/train2017/000000033471.jpg','conversations':[
            {'from':'human','value':'<image>\nWhat color?'},{'from':'gpt','value':'White and red.'}]}
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('train.json',json.dumps([sample]))
            z.writestr('images/a/000000033471.jpg',b'one')
            z.writestr('images/b/000000033471.jpg',b'two')
        with self.assertRaises(ValueError): inspect_zip(path)
    def test_config_rejects_unsupported_and_nonfinite(self):
        self.assertEqual(validate_config({}),DEFAULTS)
        for raw in ({'quantization_bits':4},{'learning_rate':float('nan')},
                    {'eval_strategy':'steps'},{'per_device_train_batch_size':0},
                    {'max_steps':0},{'seed':1.5},{'arbitrary_shell':'bad'}):
            with self.subTest(raw=raw), self.assertRaises(ValueError): validate_config(raw)
    def test_text_normalization_and_rejection(self):
        for extension, text in (
            ('.json', json.dumps([{'instruction':'Question','input':'Context','output':'Answer'}])),
            ('.jsonl', json.dumps({'prompt':'Question','response':'Answer'})),
            ('.txt', json.dumps({'prompt':'Question','response':'Answer'})),
            ('.csv', 'prompt,response\nQuestion,Answer\n')):
            path=Path(TEMP.name)/('text'+extension); path.write_text(text)
            samples=inspect_dataset(path)
            self.assertNotIn('image',samples[0])
            self.assertEqual(samples[0]['conversations'][1]['value'],'Answer')
        for row in ({'prompt':'Question'}, {'prompt':'<image>','response':'Answer'},
                    {'prompt':'Question','response':'Answer','image':'/etc/passwd'}):
            path=Path(TEMP.name)/'bad.json'; path.write_text(json.dumps([row]))
            with self.assertRaises(ValueError): inspect_dataset(path)
        path=Path(TEMP.name)/'plain.txt'; path.write_text('Unlabeled prose')
        with self.assertRaises(ValueError): inspect_dataset(path)

    def test_factory_recipe_combinations(self):
        for recipe,tune in [('common','full'),('common','frozen'),('qlora_int8','qlora')]:
            self.assertEqual(validate_config({'training_recipe':recipe,'tune_type_llm':tune})['training_recipe'],recipe)
        for cfg in ({'training_recipe':'common'}, {'training_recipe':'qlora_int8'},
                    {'load_best_model_at_end':True}, {'early_stopping_patience':1},
                    {'conv_version':'pretrain'}, {'lora_r':True},
                    {'training_recipe':'common','tune_type_llm':'frozen','tune_type_connector':'frozen'}):
            with self.subTest(cfg=cfg),self.assertRaises(ValueError): validate_config(cfg)

    def test_model_resolution_is_architecture_not_size(self):
        from unittest.mock import patch
        from app.services.tinyllava_sources import resolve_source, supported_source
        from app.config import settings
        root=Path(TEMP.name)/'models'; root.mkdir(exist_ok=True)
        native=root/'future-custom-7b'; native.mkdir(exist_ok=True)
        config={'model_type':'tinyllava','text_config':{'model_type':'qwen2'},
                'vision_config':{'model_type':'siglip_vision_model','image_size':384}}
        (native/'config.json').write_text(json.dumps(config))
        (native/'model.safetensors').write_bytes(b'test fixture')
        (native/'preprocessor_config.json').write_text(json.dumps({'size':{'height':384,'width':384}}))
        profiles=root/'profiles.json'; profiles.write_text(json.dumps({'architectures':{
            'qwen2:siglip_vision_model':{'conv_version':'qwen2_base'}}}))
        with patch.object(settings,'HXPROJECT_ROOT',str(root)),patch.object(settings,'TINYLLAVA_MODEL_PROFILES',str(profiles)):
            self.assertEqual(resolve_source(str(native))['source'],str(native))
            config['text_config']['model_type']='unsupported'
            (native/'config.json').write_text(json.dumps(config))
            self.assertFalse(supported_source(str(native)))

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
