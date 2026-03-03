"""算力节点：GPU/昇腾节点注册、标签、状态、容量"""
from sqlalchemy import String, DateTime, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column
from datetime import datetime

from app.database import Base


class ComputeNode(Base):
    __tablename__ = "compute_nodes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255))
    host: Mapped[str] = mapped_column(String(255), default="")  # 主机名或 IP，空表示本机
    port: Mapped[int] = mapped_column(Integer, default=0)  # 可选，agent 上报端口
    vendor: Mapped[str] = mapped_column(String(32), default="nvidia")  # nvidia | ascend
    device_count: Mapped[int] = mapped_column(Integer, default=1)  # 卡数
    labels: Mapped[str] = mapped_column(Text, default="[]")  # JSON 数组，如 ["A100","train"]
    status: Mapped[str] = mapped_column(String(32), default="online")  # online | offline | maintenance
    capacity: Mapped[str] = mapped_column(Text, default="{}")  # JSON，如 {"vram_per_device_gb": 40}
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
