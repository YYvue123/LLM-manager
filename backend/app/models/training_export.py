"""Serving export attempts are independent of successful training attempts."""
from datetime import datetime
from sqlalchemy import String, Text, Integer, DateTime, Boolean, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base

class TrainingExport(Base):
    __tablename__ = 'training_exports'
    __table_args__ = (UniqueConstraint('run_id', 'attempt'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    attempt: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default='pending', index=True)
    output_path: Mapped[str] = mapped_column(Text, default='')
    model_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    gpu_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    process_started: Mapped[str] = mapped_column(String(100), default='')
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    heartbeat: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default='')
    failure_stage: Mapped[str] = mapped_column(String(32), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
