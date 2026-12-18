"""Bounded OpenAI-compatible dispatch to healthy, authorized local serving UIDs."""
import asyncio
import json
import time
import uuid
import httpx
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from app.config import settings
from app.models import PromptTemplate
from app.services.model_scheduler import search_candidates,rank_candidates
from app.services.routing_runtime import acquire,release
from app.services.real_model_env import xinference_endpoint,apply_system_prompt,public_model_id
from app.services.semantic_router import route_by_text
from app.services.inference_image import validate_image_data_url


def validate_messages(messages):
    total=0;images=0
    result=[]
    for message in messages:
        item=dict(message);content=item['content']
        if isinstance(content,str): total+=len(content)
        elif isinstance(content,list) and item['role']=='user':
            if len(content)>8: raise ValueError('Too many message parts')
            for part in content:
                if not isinstance(part,dict): raise ValueError('Invalid message part')
                if part.get('type')=='text' and isinstance(part.get('text'),str): total+=len(part['text'])
                elif part.get('type')=='image_url' and isinstance(part.get('image_url'),dict):
                    if not validate_image_data_url(part['image_url'].get('url')): raise ValueError('Image data URL is required')
                    images+=1
                else: raise ValueError('Only text and data-URL images are supported')
        else: raise ValueError('Message content must be text or user multimodal parts')
        result.append(item)
    if total>64000 or images>1: raise ValueError('Maximum 64000 characters and one image per request')
    if not any(m['role']=='user' for m in result): raise ValueError('At least one user message is required')
    return result,images

def buffered_stream(uid):
    prefixes=[prefix.strip() for prefix in settings.ROUTING_BUFFERED_STREAM_PREFIXES.split(',') if prefix.strip()]
    return any(uid.startswith(prefix) for prefix in prefixes)

async def dispatch(db,current,body):
    request_id=uuid.uuid4().hex
    user_id=current.id if current is not None else 0
    try: messages,images=validate_messages([message.model_dump() for message in body.messages])
    except ValueError as exc: raise HTTPException(400,str(exc)) from exc
    capabilities=list(body.capabilities);scenarios=list(body.scenarios);rule=None
    if body.use_rules:
        text=' '.join(m['content'] for m in messages if m['role']=='user' and isinstance(m['content'],str))
        rule=await route_by_text(db,text)
        if rule['matched']:
            if rule['capability_code'] and not capabilities: capabilities=[rule['capability_code']]
            if rule['scenario_code'] and not scenarios: scenarios=[rule['scenario_code']]
    candidates=await search_candidates(db,capabilities,scenarios,body.source,limit=None,current=current)
    candidates=[item for item in candidates if item['ready'] and (not images or item['supports_vision'])]
    if body.model!='auto': candidates=[item for item in candidates if item['uid']==body.model]
    if rule and rule.get('model_chain'):
        allowed={(step.get('model_type'),step.get('id')) for step in rule['model_chain'] if isinstance(step,dict)}
        candidates=[item for item in candidates if any((ref['model_type'],ref['id']) in allowed for ref in item.get('model_refs',[item]))]
    candidates=rank_candidates(candidates,body.strategy)
    if not candidates: raise HTTPException(503,'No healthy authorized model matches this request',headers={'Retry-After':'5'})
    deadline=time.time()+max(1,min(settings.ROUTING_REQUEST_TIMEOUT_SECONDS,600))
    attempts=0;last_status=503
    for candidate in candidates:
        if attempts>=max(1,min(settings.ROUTING_MAX_ATTEMPTS,5)) or time.time()>=deadline: break
        uid=candidate['uid']
        track=candidate.get('route_key') or public_model_id(uid, candidate.get('hardware_type'))
        token=await acquire(track,deadline)
        if not token: continue
        attempts+=1;started=time.monotonic();status='upstream_error'
        client=None;response=None;transferred=False
        try:
            template=await db.get(PromptTemplate,candidate['prompt_template_id']) if candidate['prompt_template_id'] else None
            native_stream=body.stream and not buffered_stream(uid)
            payload=dict(model=uid,messages=apply_system_prompt(messages,template.system_prompt if template and template.is_active else ''),
                stream=native_stream,max_tokens=body.max_tokens,temperature=body.temperature,top_p=body.top_p)
            remaining=min(deadline-time.time(),max(1,settings.ROUTING_ATTEMPT_TIMEOUT_SECONDS))
            client=httpx.AsyncClient(timeout=httpx.Timeout(remaining,connect=min(5,remaining)))
            request=client.build_request('POST',xinference_endpoint(candidate.get('hardware_type'))+'/v1/chat/completions',json=payload)
            response=await asyncio.wait_for(client.send(request,stream=native_stream),remaining)
            if response.status_code>=400:
                last_status=response.status_code
                if response.status_code not in (404,408,429) and response.status_code<500:
                    status='client_error'
                    raise HTTPException(400,'Inference backend rejected the request; check message and context limits')
                continue
            if native_stream:
                if 'text/event-stream' not in response.headers.get('content-type',''):
                    raise ValueError('Upstream did not return an SSE stream')
                transferred=True
                return StreamingResponse(stream_response(response,client,token,track,request_id,user_id,started,deadline),
                    media_type='text/event-stream',headers={'X-Request-ID':request_id,'X-Routed-Model':uid,'X-Stream-Mode':'native','Cache-Control':'no-cache','X-Accel-Buffering':'no'})
            result=response.json()
            if not isinstance(result.get('choices'),list) or not result['choices']: raise ValueError('Invalid inference response')
            status='success'
            result['routing']=dict(request_id=request_id,model_uid=uid,model_type=candidate['model_type'],model_id=candidate['id'],
                strategy=body.strategy,attempts=attempts,rule_id=rule.get('rule_id') if rule else None)
            if body.stream:
                transferred=True
                return StreamingResponse(sse_from_completion(result,response,client,token,track,request_id,user_id,started),
                    media_type='text/event-stream',headers={'X-Request-ID':request_id,'X-Routed-Model':uid,'X-Stream-Mode':'buffered_completion','Cache-Control':'no-cache','X-Accel-Buffering':'no'})
            return result
        except (asyncio.CancelledError,GeneratorExit):
            status='cancelled';raise
        except (httpx.TimeoutException,asyncio.TimeoutError): status='timeout';last_status=504
        except (httpx.HTTPError,ValueError,KeyError): status='upstream_error';last_status=502
        finally:
            if not transferred:
                if response is not None: await response.aclose()
                if client is not None: await client.aclose()
                await asyncio.shield(release(token,track,request_id,user_id,status,(time.monotonic()-started)*1000))
    if attempts==0: raise HTTPException(429,'Matching model capacity is occupied or its circuit is open',headers={'Retry-After':'5'})
    raise HTTPException(504 if last_status==504 else 503,'All eligible inference attempts failed',headers={'Retry-After':'5','X-Request-ID':request_id})

def completion_sse_bytes(result,uid,request_id):
    content=(result['choices'][0].get('message') or {}).get('content') or ''
    chunk=dict(id=result.get('id') or request_id,created=result.get('created') or int(time.time()),object='chat.completion.chunk',model=result.get('model') or uid,
        choices=[dict(index=0,delta=dict(role='assistant',content=content),finish_reason=result['choices'][0].get('finish_reason') or 'stop')])
    return f"data: {json.dumps(chunk,ensure_ascii=False)}\n\n".encode(), b'data: [DONE]\n\n'

async def sse_from_completion(result,response,client,token,uid,request_id,user_id,started):
    status='success'
    try:
        first,done=completion_sse_bytes(result,uid,request_id)
        yield first; yield done
    except (asyncio.CancelledError,GeneratorExit):
        status='cancelled';raise
    except Exception:
        status='stream_error'
        yield b'data: {"error":{"message":"Inference stream interrupted","type":"upstream_error"}}\n\ndata: [DONE]\n\n'
    finally:
        await response.aclose();await client.aclose()
        await asyncio.shield(release(token,uid,request_id,user_id,status,(time.monotonic()-started)*1000))


async def stream_response(response,client,token,uid,request_id,user_id,started,deadline):
    status='upstream_error'
    try:
        lines=response.aiter_lines().__aiter__()
        while True:
            try: line=await asyncio.wait_for(lines.__anext__(),max(.001,deadline-time.time()))
            except StopAsyncIteration: raise ValueError('Upstream stream ended before DONE')
            if line.startswith('data:'):
                value=line[5:].strip()
                if value=='[DONE]':
                    status='success'
                    yield b'data: [DONE]\n\n'
                    return
                if value and json.loads(value).get('error'): raise ValueError('Upstream stream error')
            yield (line+'\n').encode()
    except (asyncio.CancelledError,GeneratorExit):
        status='cancelled';raise
    except (httpx.HTTPError,ValueError,asyncio.TimeoutError):
        status='stream_error'
        yield b'data: {"error":{"message":"Inference stream interrupted","type":"upstream_error"}}\n\ndata: [DONE]\n\n'
    finally:
        try:
            await response.aclose();await client.aclose()
        finally:
            await asyncio.shield(release(token,uid,request_id,user_id,status,(time.monotonic()-started)*1000))
