import asyncio
import time
import unittest
from unittest.mock import patch,AsyncMock
from test_tinyllava_training import TEMP
from app.database import init_db,async_session
from app.models.routing import RoutingState,RoutingLease,RoutingAttempt
from app.services.routing_runtime import acquire,release,snapshot
from app.services.model_scheduler import rank_candidates,search_candidates
from app.services.inference_router import validate_messages
from app.config import settings
from app.models import BaseModel,FinetunedModel,User
from sqlalchemy import select,delete

class RoutingStateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await init_db()
        async with async_session() as db:
            for cls in (RoutingLease,RoutingAttempt,RoutingState): await db.execute(delete(cls))
            await db.commit()
    async def test_request_history_pagination_and_scope(self):
        from app.api.schedule import routing_requests
        async with async_session() as db:
            user=User(username='routing-history-user',password_hash='unused')
            db.add(user)
            await db.flush()
            uid=user.id
            for caller in (uid,0,987654321,uid):
                db.add(RoutingAttempt(request_id='history',user_id=caller,uid='test',
                                      status='success',latency_ms=10,created_at=1700000000))
            await db.commit()
            with patch('app.api.schedule.get_user_data_scope',AsyncMock(return_value='all')):
                first=await routing_requests(limit=2,page=1,db=db,current=user)
                second=await routing_requests(limit=2,page=2,db=db,current=user)
                self.assertEqual(first['total'],4)
                self.assertEqual(first['items'][0]['caller'],'routing-history-user')
                self.assertEqual(first['items'][1]['caller'],'已删除用户 #987654321')
                self.assertEqual(second['items'][0]['caller'],'公共 API / 系统调用')
                self.assertFalse({x['id'] for x in first['items']} & {x['id'] for x in second['items']})
                self.assertEqual(first['items'][0]['created_at'],1700000000)
            with patch('app.api.schedule.get_user_data_scope',AsyncMock(return_value='own')):
                own=await routing_requests(limit=1,page=2,db=db,current=user)
                self.assertEqual(own['total'],2)
                self.assertEqual(len(own['items']),1)
                self.assertEqual(own['items'][0]['user_id'],uid)
                empty=await routing_requests(limit=1,page=3,db=db,current=user)
                self.assertEqual(empty['items'],[])
            await db.delete(user)
            await db.commit()

    async def test_concurrent_limit_and_expired_lease(self):
        with patch.object(settings,'ROUTING_MAX_INFLIGHT_PER_MODEL',2):
            tokens=await asyncio.gather(*(acquire('test-limit',time.time()+30) for _ in range(8)))
            self.assertEqual(sum(token is not None for token in tokens),2)
            self.assertEqual((await snapshot(['test-limit']))['test-limit']['inflight'],2)
            for token in tokens:
                if token: await release(token,'test-limit','request',1,'success',20)
            self.assertEqual((await snapshot(['test-limit']))['test-limit']['inflight'],0)
            async with async_session() as db:
                db.add(RoutingLease(token='expired',uid='test-limit',expires_at=time.time()-1));await db.commit()
            self.assertIsNotNone(await acquire('test-limit',time.time()+30))
    async def test_direct_inference_shares_admission(self):
        from fastapi import HTTPException
        from app.services.real_model_env import chat_completion
        with patch.object(settings,'ROUTING_MAX_INFLIGHT_PER_MODEL',1):
            token=await acquire('direct-shared',time.time()+30)
            with self.assertRaises(HTTPException) as error:
                await chat_completion('direct-shared','hello')
            self.assertEqual(error.exception.status_code,429)
            await release(token,'direct-shared','request',1,'success',10)
            self.assertEqual((await snapshot(['direct-shared']))['direct-shared']['inflight'],0)

    async def test_circuit_and_idempotent_release(self):
        with patch.object(settings,'ROUTING_FAILURE_THRESHOLD',1):
            token=await acquire('test-circuit',time.time()+30)
            await release(token,'test-circuit','request',1,'upstream_error',10)
            await release(token,'test-circuit','request',1,'upstream_error',10)
            self.assertIsNone(await acquire('test-circuit',time.time()+30))
            state=(await snapshot(['test-circuit']))['test-circuit']
            self.assertEqual(state['errors'],1);self.assertTrue(state['circuit_open'])
    async def test_scope_health_and_duplicate_uid(self):
        async with async_session() as db:
            await db.execute(delete(BaseModel));await db.execute(delete(FinetunedModel))
            db.add_all([BaseModel(name='own base',created_by=12,serving_name='uid-own'),
                        FinetunedModel(name='own copy',created_by=12,serving_name='uid-own'),
                        FinetunedModel(name='private',created_by=99,serving_name='uid-private')]);await db.commit()
            with patch('app.services.model_scheduler.get_user_data_scope',AsyncMock(return_value='own')),patch('app.services.model_scheduler.serving_health',AsyncMock(return_value=({'uid-own':{'id':'uid-own'},'uid-private':{'id':'uid-private'}},True))):
                result=await search_candidates(db,current=User(id=12),limit=None)
                self.assertEqual(len(result),1);self.assertTrue(result[0]['ready'])
                self.assertEqual(len(result[0]['model_refs']),2)

class DispatchTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp=RoutingStateTests.asyncSetUp
    async def test_failover_calls_second_real_transport_and_releases(self):
        import httpx,json
        from app.services.inference_router import dispatch
        from app.api.schedule import RoutedChat
        real_client=httpx.AsyncClient;seen=[]
        async def upstream(request):
            uid=json.loads(request.content)['model'];seen.append(uid)
            return httpx.Response(503) if uid=='first' else httpx.Response(200,json={'choices':[{'message':{'content':'actual response'}}]})
        def client(**kwargs):return real_client(transport=httpx.MockTransport(upstream),**kwargs)
        candidates=[dict(id=i,uid=uid,model_type='finetuned',ready=True,available=True,inflight=0,last_selected=0,supports_vision=True,prompt_template_id=None) for i,uid in enumerate(['first','second'])]
        with patch('app.services.inference_router.search_candidates',AsyncMock(return_value=candidates)),patch('app.services.inference_router.httpx.AsyncClient',client):
            result=await dispatch(AsyncMock(),User(id=12),RoutedChat(messages=[{'role':'user','content':'test'}]))
        self.assertEqual(seen,['first','second']);self.assertEqual(result['routing']['attempts'],2)
        self.assertEqual(result['choices'][0]['message']['content'],'actual response')
        self.assertTrue(all(state['inflight']==0 for state in (await snapshot(['first','second'])).values()))
    async def test_stream_complete_releases_lease(self):
        import httpx,json
        from app.services.inference_router import dispatch
        from app.api.schedule import RoutedChat
        real_client=httpx.AsyncClient;seen=[]
        def client(**kwargs):
            async def upstream(request):
                payload=json.loads(request.content);seen.append(payload)
                return httpx.Response(200,json={'choices':[{'message':{'content':'hello'}}]})
            return real_client(transport=httpx.MockTransport(upstream),**kwargs)
        candidates=[dict(id=1,uid='tinyllava-qwen-stream',model_type='finetuned',ready=True,available=True,inflight=0,last_selected=0,supports_vision=True,prompt_template_id=None)]
        with patch('app.services.inference_router.search_candidates',AsyncMock(return_value=candidates)),patch('app.services.inference_router.httpx.AsyncClient',client):
            response=await dispatch(AsyncMock(),User(id=12),RoutedChat(messages=[{'role':'user','content':'test'}],stream=True))
            chunks=[chunk async for chunk in response.body_iterator]
        body=b''.join(chunks)
        self.assertFalse(seen[0]['stream'])
        self.assertIn(b'hello',body);self.assertIn(b'[DONE]',body);self.assertNotIn(b'upstream_error',body)
        self.assertEqual((await snapshot(['tinyllava-qwen-stream']))['tinyllava-qwen-stream']['inflight'],0)

    async def test_native_stream_is_incremental_and_releases(self):
        import httpx,json
        from app.services.inference_router import dispatch
        from app.api.schedule import RoutedChat
        real_client=httpx.AsyncClient;gate=asyncio.Event();seen=[]
        class LiveStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'data: {"choices":[{"delta":{"content":"first"}}]}\n\n'
                await gate.wait()
                yield b'data: [DONE]\n\n'
        async def upstream(request):
            seen.append(json.loads(request.content)['stream'])
            return httpx.Response(200,headers={'content-type':'text/event-stream'},stream=LiveStream())
        def client(**kwargs):return real_client(transport=httpx.MockTransport(upstream),**kwargs)
        candidates=[dict(id=1,uid='native-stream',model_type='finetuned',ready=True,available=True,inflight=0,last_selected=0,supports_vision=True,prompt_template_id=None)]
        with patch('app.services.inference_router.search_candidates',AsyncMock(return_value=candidates)),patch('app.services.inference_router.httpx.AsyncClient',client):
            response=await dispatch(AsyncMock(),User(id=12),RoutedChat(messages=[{'role':'user','content':'test'}],stream=True))
            first=await asyncio.wait_for(response.body_iterator.__anext__(),1)
            self.assertIn(b'first',first);self.assertFalse(gate.is_set())
            gate.set();remaining=b''.join([chunk async for chunk in response.body_iterator])
        self.assertEqual(seen,[True]);self.assertIn(b'[DONE]',remaining)
        self.assertEqual(response.headers['x-stream-mode'],'native')
        self.assertEqual((await snapshot(['native-stream']))['native-stream']['inflight'],0)

class InputAndRanking(unittest.TestCase):
    def test_rank_does_not_pretruncate_before_sort(self):
        candidates=[dict(id=i,uid=str(i),available=True,ready=True,inflight=10-i,last_selected=0) for i in range(10)]
        self.assertEqual(rank_candidates(candidates)[0]['id'],9)
        self.assertEqual(rank_candidates(candidates,'priority')[0]['id'],0)
    def test_reject_external_images_missing_url_and_oversize(self):
        for value in ('https://example.com/image.png',None):
            with self.assertRaises(ValueError):validate_messages([{'role':'user','content':[{'type':'image_url','image_url':{'url':value}}]}])
        with self.assertRaises(ValueError):validate_messages([{'role':'user','content':'x'*64001}])
        messages,count=validate_messages([{'role':'user','content':'Hello'},{'role':'assistant','content':'Hi'},{'role':'user','content':'Continue'}])
        self.assertEqual(count,0);self.assertEqual(len(messages),3)
    def test_sse_wraps_completed_upstream_json(self):
        from app.services.inference_router import completion_sse_bytes
        first,done=completion_sse_bytes({'choices':[{'message':{'content':'red'}}]},'uid','req')
        self.assertIn(b'red',first);self.assertEqual(done,b'data: [DONE]\n\n')

if __name__=='__main__':unittest.main()
