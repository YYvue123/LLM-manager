"""能力分类 - 多层级模型能力映射的中层（Taxonomy）"""
from sqlalchemy import String, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Capability(Base):
    __tablename__ = "capabilities"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)  # 如 semantic_parsing, text_generation
    name: Mapped[str] = mapped_column(String(128))  # 展示名，如 语义解析、文本生成
    description: Mapped[str] = mapped_column(Text, default="")
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 可选层级
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
