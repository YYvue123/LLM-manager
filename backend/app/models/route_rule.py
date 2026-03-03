"""语义路由规则 - 关键词/模式 -> 场景+能力+模型链"""
from sqlalchemy import String, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class RouteRule(Base):
    __tablename__ = "route_rules"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128))  # 规则名称
    keyword_pattern: Mapped[str] = mapped_column(String(500))  # 关键词，多个用逗号分隔，命中任一即匹配
    scenario_code: Mapped[str] = mapped_column(String(64), default="")  # 建议场景
    capability_code: Mapped[str] = mapped_column(String(64), default="")  # 建议能力
    model_chain: Mapped[str] = mapped_column(Text, default="[]")  # JSON 数组，如 [{"model_type":"finetuned","id":1},{"model_type":"base","id":2}]
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
