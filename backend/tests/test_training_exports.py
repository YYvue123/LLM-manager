import base64
from io import BytesIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from PIL import Image
from test_tinyllava_training import TEMP
from app.database import init_db, async_session
from app.models import Task, TrainingRun, TrainingExport, FinetunedModel
from app.services.training_artifacts import enqueue_export, register_model
from app.services.inference_image import validate_image_data_url
from app.services.real_model_env import apply_system_prompt

class InlineImageTests(unittest.TestCase):
    def test_valid_image(self):
        data=BytesIO(); Image.new('RGB',(4,4),'red').save(data,format='PNG')
        url='data:image/png;base64,'+base64.b64encode(data.getvalue()).decode()
        self.assertEqual(validate_image_data_url(url),url)
    def test_reject_remote_and_invalid_content(self):
        for data in ('http://127.0.0.1/private','data:image/svg+xml;base64,PHN2Zz4=',
                     'data:image/png;base64,YmFk','data:image/png;base64,%%%'):
            with self.subTest(data=data), self.assertRaises(ValueError): validate_image_data_url(data)
    def test_system_prompt_keeps_image_and_input_unchanged(self):
        original=[{'role':'user','content':[{'type':'image_url','image_url':{'url':'data:test'}},{'type':'text','text':'Describe'}]}]
        result=apply_system_prompt(original,'Be concise')
        self.assertEqual(result[1]['content'][1],original[0]['content'][0])
        self.assertIn('Be concise',result[1]['content'][0]['text'])
        self.assertEqual(len(original[0]['content']),2)

class ExportStateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self): await init_db()
    async def create_run(self,db):
        task=Task(name='export test',dataset_id=1,status='completed',source_name='0.5B')
        db.add(task); await db.flush()
        run=TrainingRun(task_id=task.id,attempt=1,status='completed',config_json='{}',output_path=str(Path(TEMP.name)/str(task.id)))
        db.add(run); await db.commit()
        return task,run
    async def test_enqueue_idempotent_and_retry_does_not_retrain(self):
        async with async_session() as db:
            task,run=await self.create_run(db)
            first=await enqueue_export(db,run); await db.commit()
            same=await enqueue_export(db,run)
            self.assertEqual(first.id,same.id)
            first.status='failed'; await db.commit()
            new=await enqueue_export(db,run); await db.commit()
            self.assertEqual(new.attempt,2)
            self.assertNotEqual(new.output_path,first.output_path)
            self.assertEqual(run.status,'completed')
            self.assertEqual(task.status,'completed')
    async def test_registration_idempotent(self):
        from sqlalchemy import select,func
        async with async_session() as db:
            task,run=await self.create_run(db)
            export=await enqueue_export(db,run); await db.commit()
            folder=Path(export.output_path)/'serving'; folder.mkdir(parents=True)
            (folder/'model.safetensors').write_bytes(b'test weight size')
            deploy={'model_uid':f'test-{run.id}','model_path':str(folder)}
            first=await register_model(db,export,run,deploy)
            second=await register_model(db,export,run,deploy)
            self.assertEqual(first,second)
            count=await db.scalar(select(func.count()).select_from(FinetunedModel).where(FinetunedModel.task_id==task.id))
            self.assertEqual(count,1)
            self.assertEqual(task.created_model_id,first)

    async def test_deletion_retains_training_and_allows_export_retry(self):
        from unittest.mock import AsyncMock
        from starlette.requests import Request
        from app.api.models import delete_model
        from app.models import User
        async with async_session() as db:
            task,run=await self.create_run(db)
            export=await enqueue_export(db,run); await db.commit()
            folder=Path(export.output_path)/'serving'; folder.mkdir(parents=True)
            (folder/'model.safetensors').write_bytes(b'test weight size')
            mid=await register_model(db,export,run,{'model_uid':f'test-{run.id}','model_path':str(folder)})
            request=Request({'type':'http','headers':[],'client':('127.0.0.1',123)})
            user=User(id=1,username='unit',role='admin')
            with patch('app.api.models.get_user_data_scope',AsyncMock(return_value='all')):
                await delete_model(mid,request,db,user)
            self.assertIsNone(task.created_model_id)
            self.assertEqual(export.status,'failed')
            self.assertEqual(run.status,'completed')
            self.assertTrue((folder/'model.safetensors').exists())
            new=await enqueue_export(db,run)
            self.assertEqual(new.attempt,2)
