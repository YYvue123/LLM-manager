"""Live serving discovery, access-scoped capability filtering and request-load ranking."""
import json
import httpx
from sqlalchemy import select
from app.models import BaseModel as BaseModelRecord, FinetunedModel, ComputeNode
from app.services.rbac import get_user_data_scope
from app.services.real_model_env import public_model_id, xinference_endpoint
from app.services.routing_runtime import snapshot
from app.config import settings


def _parse_tags(value):
    try:
        tags=json.loads(value or '[]')
        return [str(x) for x in tags] if isinstance(tags,list) else []
    except (ValueError,TypeError): return []

async def serving_health():
    loaded = {"nvidia": {}, "ascend": {}}
    reachable = {"nvidia": False, "ascend": False}
    async with httpx.AsyncClient(timeout=3) as client:
        for vendor in ("nvidia", "ascend"):
            try:
                response = await client.get(xinference_endpoint(vendor) + "/v1/models")
                response.raise_for_status()
                data = response.json()["data"]
                loaded[vendor] = {item["id"]: item for item in data if isinstance(item, dict) and item.get("id")}
                reachable[vendor] = True
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                continue
    return loaded, reachable

async def get_gpu_load_for_schedule():
    try:
        from app.api.system_monitor import _get_gpu_info
        gpu=await _get_gpu_info();gpus=gpu.get('gpus',[]) if gpu.get('available') else []
        if gpus:
            by_vendor = {}
            for card in gpus:
                by_vendor.setdefault(card.get('vendor', 'nvidia'), []).append(card.get('utilization_percent'))
            groups = {}
            for vendor, values in by_vendor.items():
                measured = [value for value in values if value is not None]
                groups[vendor] = dict(gpu_count=len(values),
                    avg_utilization=round(sum(measured)/len(measured), 1) if measured else None)
            measured = [card['utilization_percent'] for card in gpus if card.get('utilization_percent') is not None]
            return dict(available=True, avg_utilization=round(sum(measured)/len(measured), 1) if measured else None,
                        gpu_count=len(gpus), vendors=groups)
    except Exception: pass
    return dict(available=False,avg_utilization=None,gpu_count=0)

async def search_candidates(db,capability_codes=None,scenario_codes=None,source='both',max_vram_gb=None,limit=20,current=None):
    scope=await get_user_data_scope(db,current) if current else 'all'
    loaded,reachable=await serving_health()
    nodes={n.id:n for n in (await db.scalars(select(ComputeNode))).all()}
    out=[];seen={}
    for kind,cls in [('finetuned',FinetunedModel),('base',BaseModelRecord)]:
        if source not in ('both',kind): continue
        query=select(cls).order_by(cls.id)
        if scope=='own':
            query=query.where((cls.created_by==current.id)|(cls.created_by.is_(None))) if kind=='base' else query.where(cls.created_by==current.id)
        for model in (await db.scalars(query)).all():
            capabilities=_parse_tags(model.capability_tags);scenarios=_parse_tags(model.scenario_tags)
            if not set(capability_codes or []).issubset(capabilities) or not set(scenario_codes or []).issubset(scenarios): continue
            vram=model.vram_gb
            if max_vram_gb is not None and (vram is None or vram>max_vram_gb): continue
            try: config=json.loads(model.deploy_config_json or '{}')
            except (ValueError,TypeError): config={}
            uid=model.serving_name or config.get('model_uid') or ''
            hardware=model.hardware_type or 'nvidia'
            identity=(uid, hardware)
            if uid and identity in seen:
                seen[identity]['model_refs'].append({'model_type':kind,'id':model.id})
                continue
            node=nodes.get(getattr(model,'deployed_node_id',None))
            node_ok=not getattr(model,'deployed_node_id',None) or (node is not None and node.status=='online')
            live=loaded.get(hardware, {}).get(uid, {})
            vendor_up=bool(reachable.get(hardware))
            ready=bool(live) and node_ok
            ability=live.get('model_ability',[])
            out.append(dict(model_type=kind,id=model.id,name=model.name,version=model.version,
                uid=uid,vram_gb=vram,quantization_type=model.quantization_type,hardware_type=hardware,
                capability_tags=capabilities,scenario_tags=scenarios,deployed=bool(live),ready=ready,
                health='ready' if ready else ('unknown' if not vendor_up else 'node_offline' if not node_ok else 'not_loaded'),
                supports_vision='vision' in ability,context_length=live.get('context_length') or config.get('context_length'),
                prompt_template_id=getattr(model,'prompt_template_id',None),endpoint=xinference_endpoint(hardware),
                route_key=public_model_id(uid, hardware),model_refs=[{'model_type':kind,'id':model.id}]))
            if uid: seen[identity]=out[-1]
    states=await snapshot([item['route_key'] for item in out if item.get('route_key')])
    for item in out:
        item.update(states.get(item['route_key'],dict(inflight=0,circuit_open=False,last_selected=0,latency_ms=0,successes=0,errors=0)))
        prefixes=[p.strip() for p in settings.ROUTING_BUFFERED_STREAM_PREFIXES.split(',') if p.strip()]
        item['stream_mode']='buffered_completion' if any(item['uid'].startswith(p) for p in prefixes) else 'native'
        item['capacity']=max(1,settings.ROUTING_MAX_INFLIGHT_PER_MODEL)
        item['available']=item['ready'] and not item['circuit_open'] and item['inflight']<item['capacity']
    return out if limit is None else out[:limit]

def rank_candidates(items,strategy='least_busy'):
    def score(item):
        prefix=(not item['available'],not item['ready'])
        if strategy=='round_robin': return (*prefix,item['last_selected'],item['uid'])
        if strategy=='priority': return (*prefix,item['id'],item['uid'])
        return (*prefix,item['inflight'],item['last_selected'],item['uid'])
    return sorted(items,key=score)

async def schedule_rank(db,capability_codes=None,scenario_codes=None,source='both',max_vram_gb=None,top_k=5,current=None,strategy='least_busy'):
    candidates=await search_candidates(db,capability_codes,scenario_codes,source,max_vram_gb,limit=None,current=current)
    return dict(candidates=rank_candidates(candidates,strategy)[:top_k],gpu_load=await get_gpu_load_for_schedule(),
        total_matched=len(candidates),ready_count=sum(item['available'] for item in candidates),strategy=strategy)
