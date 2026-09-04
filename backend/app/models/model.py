"""微调模型 - 基于基础模型或已有微调模型训练得到"""
from sqlalchemy import String, DateTime, Integer, Float, Text
from sqlalchemy.orm import Mapped, mapped_column
from datetime import datetime

from app.database import Base


class FinetunedModel(Base):
    __tablename__ = "finetuned_models"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_by: Mapped[int] = mapped_column(Integer, nullable=True)  # 训练任务创建者
    name: Mapped[str] = mapped_column(String(255))
    # 父模型：二选一
    parent_base_id: Mapped[int] = mapped_column(Integer, nullable=True)   # 来自基础模型 -> version v1.0
    parent_model_id: Mapped[int] = mapped_column(Integer, nullable=True)  # 来自微调模型 -> version +0.1
    # 展示用：根基础模型名称
    root_base_name: Mapped[str] = mapped_column(String(255), default="")
    version: Mapped[str] = mapped_column(String(50), default="v1.0")
    size_gb: Mapped[float] = mapped_column(Float, default=7.0)
    path: Mapped[str] = mapped_column(String(500), default="")
    deployed: Mapped[int] = mapped_column(Integer, default=0)
    endpoint: Mapped[str] = mapped_column(String(500), default="")
    deployed_node_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 部署所在算力节点，网关路由用
    deployed_gpu_indexes: Mapped[str] = mapped_column(Text, default="[]")  # 部署占用的具体 GPU index 列表，JSON 数组
    last_inference_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # 最近一次推理时间
    last_inference_prompt: Mapped[str] = mapped_column(Text, default="")  # 最近一次推理的 prompt
    last_inference_result: Mapped[str] = mapped_column(Text, default="")  # 最近一次推理的回复
    lineage: Mapped[str] = mapped_column(String(500), default="")
    task_id: Mapped[int] = mapped_column(Integer, nullable=True)
    training_config: Mapped[str] = mapped_column(Text, default="{}")  # JSON 训练参数（从 task 复制）
    mlflow_metrics: Mapped[str] = mapped_column(Text, default="{}")  # 训练 metrics（从 task 复制）
    # 能力与调度扩展（可继承 base 或单独设置）
    vram_gb: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantization_type: Mapped[str] = mapped_column(String(32), default="")
    hardware_type: Mapped[str] = mapped_column(String(32), default="nvidia")
    capability_tags: Mapped[str] = mapped_column(String(500), default="[]")  # JSON array
    scenario_tags: Mapped[str] = mapped_column(String(500), default="[]")  # JSON array
    prompt_template_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 关联提示词模板
    serving_name: Mapped[str] = mapped_column(String(255), default="")
    deploy_config_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
