"""多模型对比评估：逐条样本、LLM 裁判、人工评审、多模态 JSON 字段"""
from sqlalchemy import String, Float, Integer, Text, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from app.database import Base


class EvalTask(Base):
    """评估任务（对比实验容器）"""
    __tablename__ = "eval_tasks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    model_names_json: Mapped[str] = mapped_column(Text, default='["baseline","finetuned"]')
    # 与平台数据集 / 模型打通（可选）
    # 默认：一侧为「远程强模型」（无平台 FK，仅存展示名与后续 API 配置 JSON）；另一侧为平台内「待评估微调模型」
    dataset_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True, index=True)
    baseline_model_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("finetuned_models.id", ondelete="SET NULL"), nullable=True, index=True
    )  # 仅当「基线也用平台内微调模型」时填写；为空表示基线为远程大模型
    finetuned_model_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("finetuned_models.id", ondelete="SET NULL"), nullable=True, index=True
    )  # 待评估的微调模型（主对比对象）
    remote_reference_label: Mapped[str] = mapped_column(String(255), default="远程大模型 (Mock)")
    remote_reference_config_json: Mapped[str] = mapped_column(Text, default="{}")  # 预留：provider、model、endpoint 等
    remote_llm_config_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("remote_llm_configs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    ingest_config_json: Mapped[str] = mapped_column(Text, default="{}")
    # ready | ingesting | failed（新建任务并选数据集时先 ingesting，后台灌入完成后 ready）
    status: Mapped[str] = mapped_column(String(32), default="ready", index=True)
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    runner_pid: Mapped[int | None] = mapped_column(Integer, nullable=True)

    samples: Mapped[list["EvalSample"]] = relationship(
        "EvalSample", back_populates="task", cascade="all, delete-orphan"
    )
    summaries: Mapped[list["EvalSummary"]] = relationship(
        "EvalSummary", back_populates="task", cascade="all, delete-orphan"
    )


class EvalSample(Base):
    """单条评估样本（多模态输入存 JSON）"""
    __tablename__ = "eval_samples"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(64), ForeignKey("eval_tasks.id", ondelete="CASCADE"), index=True)
    input_json: Mapped[str] = mapped_column(Text, default="{}")
    ground_truth_json: Mapped[str] = mapped_column(Text, default="{}")

    task: Mapped["EvalTask"] = relationship("EvalTask", back_populates="samples")
    outputs: Mapped[list["EvalOutput"]] = relationship(
        "EvalOutput", back_populates="sample", cascade="all, delete-orphan"
    )
    judgements: Mapped[list["EvalJudgement"]] = relationship(
        "EvalJudgement", back_populates="sample", cascade="all, delete-orphan"
    )
    human_reviews: Mapped[list["EvalHumanReview"]] = relationship(
        "EvalHumanReview", back_populates="sample", cascade="all, delete-orphan"
    )


class EvalOutput(Base):
    """某模型对某样本的输出"""
    __tablename__ = "eval_outputs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sample_id: Mapped[str] = mapped_column(String(64), ForeignKey("eval_samples.id", ondelete="CASCADE"), index=True)
    model_name: Mapped[str] = mapped_column(String(128), index=True)
    output_json: Mapped[str] = mapped_column(Text, default="{}")
    latency: Mapped[float | None] = mapped_column(Float, nullable=True)
    tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    sample: Mapped["EvalSample"] = relationship("EvalSample", back_populates="outputs")
    metrics: Mapped[list["EvalMetric"]] = relationship(
        "EvalMetric", back_populates="output", cascade="all, delete-orphan"
    )


class EvalMetric(Base):
    """自动指标（挂到具体 output）"""
    __tablename__ = "eval_metrics"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    output_id: Mapped[str] = mapped_column(String(64), ForeignKey("eval_outputs.id", ondelete="CASCADE"), index=True)
    metric_name: Mapped[str] = mapped_column(String(128), index=True)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)

    output: Mapped["EvalOutput"] = relationship("EvalOutput", back_populates="metrics")


class EvalJudgement(Base):
    """LLM 裁判：pairwise A vs B"""
    __tablename__ = "eval_judgements"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sample_id: Mapped[str] = mapped_column(String(64), ForeignKey("eval_samples.id", ondelete="CASCADE"), index=True)
    model_a: Mapped[str] = mapped_column(String(128))
    model_b: Mapped[str] = mapped_column(String(128))
    winner: Mapped[str] = mapped_column(String(16))
    score_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_b: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    # baseline_vs_finetuned | finetuned_vs_reference | baseline_vs_reference（model_b=reference 表示 Ground Truth 参考答案）
    axis: Mapped[str] = mapped_column(String(64), default="baseline_vs_finetuned", index=True)

    sample: Mapped["EvalSample"] = relationship("EvalSample", back_populates="judgements")


class EvalHumanReview(Base):
    """人工评审"""
    __tablename__ = "eval_human_reviews"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sample_id: Mapped[str] = mapped_column(String(64), ForeignKey("eval_samples.id", ondelete="CASCADE"), index=True)
    reviewer: Mapped[str] = mapped_column(String(128))
    preferred_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    sample: Mapped["EvalSample"] = relationship("EvalSample", back_populates="human_reviews")


class EvalSummary(Base):
    """按任务与模型聚合"""
    __tablename__ = "eval_summary"

    task_id: Mapped[str] = mapped_column(String(64), ForeignKey("eval_tasks.id", ondelete="CASCADE"), primary_key=True)
    model_name: Mapped[str] = mapped_column(String(128), primary_key=True)
    avg_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    win_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    hallucination_rate: Mapped[float | None] = mapped_column(Float, nullable=True)

    task: Mapped["EvalTask"] = relationship("EvalTask", back_populates="summaries")
