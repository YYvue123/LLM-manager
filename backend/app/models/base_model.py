"""基础模型 - 预训练/开源模型，作为微调的起点"""
from sqlalchemy import String, DateTime, Integer, Float
from sqlalchemy.orm import Mapped, mapped_column
from datetime import datetime

from app.database import Base


class BaseModel(Base):
    __tablename__ = "base_models"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_by: Mapped[int] = mapped_column(Integer, nullable=True)  # 添加者 user_id
    name: Mapped[str] = mapped_column(String(255), unique=True)
    source_path: Mapped[str] = mapped_column(String(500), default="")  # HuggingFace path / local path
    version: Mapped[str] = mapped_column(String(50), default="v1.0")
    size_gb: Mapped[float] = mapped_column(Float, default=7.0)
    description: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
