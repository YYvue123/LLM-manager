"""Cross-worker inference admission, circuit state and prompt-free attempt records."""
from sqlalchemy import String, Integer, Float
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base

class RoutingState(Base):
    __tablename__='routing_states'
    uid: Mapped[str]=mapped_column(String(255),primary_key=True)
    last_selected: Mapped[float]=mapped_column(Float,default=0)
    failures: Mapped[int]=mapped_column(Integer,default=0)
    open_until: Mapped[float]=mapped_column(Float,default=0)
    successes: Mapped[int]=mapped_column(Integer,default=0)
    errors: Mapped[int]=mapped_column(Integer,default=0)
    latency_ms: Mapped[float]=mapped_column(Float,default=0)

class RoutingLease(Base):
    __tablename__='routing_leases'
    token: Mapped[str]=mapped_column(String(64),primary_key=True)
    uid: Mapped[str]=mapped_column(String(255),index=True)
    expires_at: Mapped[float]=mapped_column(Float,index=True)

class RoutingAttempt(Base):
    __tablename__='routing_attempts'
    id: Mapped[int]=mapped_column(primary_key=True,autoincrement=True)
    request_id: Mapped[str]=mapped_column(String(64),index=True)
    user_id: Mapped[int]=mapped_column(Integer,index=True)
    uid: Mapped[str]=mapped_column(String(255))
    status: Mapped[str]=mapped_column(String(32))
    latency_ms: Mapped[float]=mapped_column(Float)
    created_at: Mapped[float]=mapped_column(Float,index=True)
