"""Database-backed leases prevent per-process counters from over-admitting requests."""
import time
import uuid
from sqlalchemy import select,update,delete,func
from sqlalchemy.dialects.sqlite import insert
from app.database import async_session
from app.models.routing import RoutingState,RoutingLease,RoutingAttempt
from app.config import settings

async def snapshot(uids):
    if not uids: return {}
    now=time.time()
    async with async_session() as db:
        states=(await db.scalars(select(RoutingState).where(RoutingState.uid.in_(uids)))).all()
        counts=dict((await db.execute(select(RoutingLease.uid,func.count()).where(
            RoutingLease.uid.in_(uids),RoutingLease.expires_at>now).group_by(RoutingLease.uid))).all())
        result={uid:dict(inflight=counts.get(uid,0),last_selected=0,circuit_open=False,successes=0,errors=0,latency_ms=0) for uid in uids}
        for state in states:
            result[state.uid].update(last_selected=state.last_selected,circuit_open=state.open_until>now,
                retry_after=max(0,round(state.open_until-now)),successes=state.successes,errors=state.errors,latency_ms=round(state.latency_ms,1))
        return result

async def acquire(uid,deadline):
    now=time.time(); token=uuid.uuid4().hex
    async with async_session() as db:
        await db.execute(insert(RoutingState).values(uid=uid,last_selected=0,failures=0,open_until=0,successes=0,errors=0,latency_ms=0).on_conflict_do_nothing(index_elements=['uid']))
        # Acquire the write lock before counting. SQLite serializes competing workers.
        changed=await db.execute(update(RoutingState).where(RoutingState.uid==uid,RoutingState.open_until<=now).values(last_selected=now))
        if changed.rowcount!=1: await db.rollback(); return None
        count=await db.scalar(select(func.count()).select_from(RoutingLease).where(RoutingLease.uid==uid,RoutingLease.expires_at>now))
        if count>=max(1,settings.ROUTING_MAX_INFLIGHT_PER_MODEL): await db.rollback(); return None
        await db.execute(delete(RoutingLease).where(RoutingLease.expires_at<=now))
        await db.execute(delete(RoutingAttempt).where(RoutingAttempt.created_at<now-max(1,settings.ROUTING_LOG_RETENTION_DAYS)*86400))
        db.add(RoutingLease(token=token,uid=uid,expires_at=deadline+15))
        await db.commit()
    return token

async def release(token,uid,request_id,user_id,status,latency_ms):
    async with async_session() as db:
        removed=await db.execute(delete(RoutingLease).where(RoutingLease.token==token))
        if removed.rowcount!=1: await db.rollback(); return
        state=await db.get(RoutingState,uid)
        if status=='success':
            state.successes+=1;state.failures=0;state.open_until=0
            state.latency_ms=latency_ms if not state.latency_ms else .8*state.latency_ms+.2*latency_ms
        elif status not in ('cancelled','client_error'):
            state.errors+=1;state.failures+=1
            if state.failures>=max(1,settings.ROUTING_FAILURE_THRESHOLD): state.open_until=time.time()+max(1,settings.ROUTING_CIRCUIT_SECONDS)
        db.add(RoutingAttempt(request_id=request_id,user_id=user_id,uid=uid,status=status,latency_ms=round(latency_ms,1),created_at=time.time()))
        await db.commit()


from contextlib import asynccontextmanager
import asyncio
import httpx
from fastapi import HTTPException

@asynccontextmanager
async def tracked_request(uid,user_id=0):
    """Share admission with existing direct inference and evaluation callers."""
    started=time.monotonic();request_id=uuid.uuid4().hex
    token=await acquire(uid,time.time()+max(1,min(settings.ROUTING_REQUEST_TIMEOUT_SECONDS,600)))
    if not token: raise HTTPException(429,'Model inference capacity is occupied or its circuit is open',headers={'Retry-After':'5'})
    status='success'
    try: yield
    except asyncio.CancelledError:
        status='cancelled';raise
    except (httpx.TimeoutException,asyncio.TimeoutError):
        status='timeout';raise
    except httpx.HTTPStatusError as exc:
        status='client_error' if 400<=exc.response.status_code<500 and exc.response.status_code not in (404,408,429) else 'upstream_error'
        raise
    except Exception:
        status='upstream_error';raise
    finally:
        await asyncio.shield(release(token,uid,request_id,user_id,status,(time.monotonic()-started)*1000))
