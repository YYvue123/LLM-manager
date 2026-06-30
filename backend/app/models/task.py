from sqlalchemy import String, DateTime, Integer, Float, Text
from sqlalchemy.orm import Mapped, mapped_column
from datetime import datetime

from app.database import Base

class Task(Base):
    __tablename__ = "tasks"
    
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_by: Mapped[int] = mapped_column(Integer, nullable=True)  # 创建者 user_id
    name: Mapped[str] = mapped_column(String(255))
    # 训练源：二选一
    base_model_id: Mapped[int] = mapped_column(Integer, nullable=True)   # 来自基础模型
    parent_model_id: Mapped[int] = mapped_column(Integer, nullable=True)  # 来自微调模型（继续微调）
    source_name: Mapped[str] = mapped_column(String(255), default="")    # 展示用：基础/父模型名称
    experiment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 所属实验分组
    dataset_id: Mapped[int] = mapped_column(Integer)
    val_dataset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 可选验证集，按文件指定时使用
    gpu_count: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(50), default="pending")  # pending, running, completed, failed
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    loss_history: Mapped[str] = mapped_column(Text, default="[]")  # JSON array of loss values
    logs: Mapped[str] = mapped_column(Text, default="")
    error_message: Mapped[str] = mapped_column(String(500), default="")
    created_model_id: Mapped[int] = mapped_column(Integer, nullable=True)
    training_config: Mapped[str] = mapped_column(Text, default="{}")  # JSON 训练参数
    script_command: Mapped[str] = mapped_column(Text, default="")  # 生成的训练脚本/命令
    mlflow_metrics: Mapped[str] = mapped_column(Text, default="{}")  # 模拟 MLflow metrics JSON
    training_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # 训练开始时间
    training_duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)  # 训练时长(秒)，开始到结束
    # 定期保存与最佳步数（便于断点续训、选最佳 checkpoint）
    checkpoint_steps: Mapped[str] = mapped_column(Text, default="[]")  # JSON 数组，已保存的 checkpoint 步数
    best_checkpoint_step: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 验证集指标最优的步数
    early_stopped_at_step: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 早停发生的步数（若有）
    assigned_node_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 调度分配的算力节点
    assigned_gpu_indexes: Mapped[str] = mapped_column(Text, default="[]")  # 调度分配的具体 GPU index 列表，JSON 数组
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
