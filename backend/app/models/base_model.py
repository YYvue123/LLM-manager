"""基础模型 - 预训练/开源模型，作为微调的起点"""
from sqlalchemy import String, DateTime, Integer, Float, Text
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
    # 能力与调度扩展：显存、量化、硬件类型、能力/场景标签
    vram_gb: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantization_type: Mapped[str] = mapped_column(String(32), default="")  # none, awq, gptq
    hardware_type: Mapped[str] = mapped_column(String(32), default="nvidia")  # nvidia, ascend
    capability_tags: Mapped[str] = mapped_column(String(500), default="[]")  # JSON array of capability codes
    scenario_tags: Mapped[str] = mapped_column(String(500), default="[]")  # JSON array of scenario codes
    serving_name: Mapped[str] = mapped_column(String(255), default="")
    deploy_config_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
