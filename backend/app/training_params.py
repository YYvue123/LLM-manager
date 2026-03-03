"""训练参数规格 - 默认值、范围、校验、分组、预设"""

# 参数分组: basic=基础, lr=学习率, optimizer=优化, lora=LoRA, eval_save=评估与保存, advanced=高级(折叠)
# 默认训练配置（对齐 HuggingFace Transformers / PEFT 常用参数）
DEFAULT_TRAINING_CONFIG = {
    "learning_rate": 2e-5,
    "warmup_ratio": 0.03,
    "lr_scheduler_type": "cosine",
    "per_device_train_batch_size": 4,
    "gradient_accumulation_steps": 4,
    "num_train_epochs": 3,
    "max_seq_length": 512,
    "train_split_ratio": 1.0,  # 训练集比例，1.0=不划分，0.9=90%训练10%验证
    "weight_decay": 0.01,
    "use_lora": True,
    "quantization_bits": 0,  # 0=无量化, 4=QLoRA 4bit, 8=QLoRA 8bit
    "lora_r": 8,
    "lora_alpha": 16,
    "lora_dropout": 0.05,
    "seed": 42,
    "bf16": True,
    "fp16": False,
    # 评估策略（HuggingFace evaluation_strategy）
    "eval_strategy": "steps",  # no | steps | epoch
    "eval_steps": 100,        # 当 eval_strategy=steps 时，每 N 步评估一次
    # 保存策略
    "save_steps": 500,        # 每 N 步保存一次 checkpoint
    "save_total_limit": 3,   # 最多保留的 checkpoint 数量，0 表示不删
    # 梯度检查点（以时间换显存）
    "gradient_checkpointing": False,
    # 早停（0 表示关闭）
    "early_stopping_patience": 0,   # 连续 N 次评估无提升则停止
    "early_stopping_metric": "eval_loss",  # 监控指标，eval_loss 越小越好
}

# 参数校验范围（用于后端校验）
TRAINING_PARAMS_BOUNDS = {
    "learning_rate": (1e-6, 1e-2),
    "warmup_ratio": (0.0, 0.5),
    "lr_scheduler_type": ("cosine", "linear", "constant"),
    "per_device_train_batch_size": (1, 32),
    "gradient_accumulation_steps": (1, 128),
    "num_train_epochs": (1, 100),
    "max_seq_length": (128, 8192),
    "train_split_ratio": (0.5, 1.0),
    "weight_decay": (0.0, 0.5),
    "use_lora": (True, False),
    "quantization_bits": (0, 4, 8),
    "lora_r": (1, 128),
    "lora_alpha": (1, 128),
    "lora_dropout": (0.0, 0.5),
    "seed": (0, 2**31 - 1),
    "bf16": (True, False),
    "fp16": (True, False),
    "eval_strategy": ("no", "steps", "epoch"),
    "eval_steps": (1, 10000),
    "save_steps": (1, 10000),
    "save_total_limit": (0, 100),
    "gradient_checkpointing": (True, False),
    "early_stopping_patience": (0, 20),
    "early_stopping_metric": ("eval_loss", "train_loss", "loss"),
}


def merge_with_defaults(config: dict | None) -> dict:
    """合并用户配置与默认值"""
    if not config:
        return DEFAULT_TRAINING_CONFIG.copy()
    out = DEFAULT_TRAINING_CONFIG.copy()
    for k, v in (config or {}).items():
        if k in out and v is not None:
            out[k] = v
    return out


def validate_training_config(config: dict) -> dict:
    """校验并修正训练配置"""
    merged = merge_with_defaults(config)
    # 简单范围校验
    lr = merged.get("learning_rate", 2e-5)
    if not (1e-6 <= lr <= 1e-2):
        merged["learning_rate"] = 2e-5
    # QLoRA 需配合 LoRA 使用
    if not merged.get("use_lora", True):
        merged["quantization_bits"] = 0
    # 评估策略为 no 时不需要 eval_steps
    if merged.get("eval_strategy") == "no":
        merged["eval_steps"] = 0
    # 早停关闭时不必 load_best_model_at_end（由脚本生成时根据 patience 决定）
    return merged


# 预设配置（顺序：LoRA默认、全量微调、轻量、自定义）
TRAINING_PRESETS = {
    "lora_default": {
        "label": "LoRA 默认",
        "desc": "常用的 LoRA 微调参数",
        "config": {
            "use_lora": True,
            "learning_rate": 2e-5,
            "per_device_train_batch_size": 4,
            "num_train_epochs": 3,
            "max_seq_length": 512,
            "lora_r": 8,
            "lora_alpha": 16,
        },
    },
    "full_finetune": {
        "label": "全量微调默认",
        "desc": "关闭 LoRA，全参数微调（显存占用大）",
        "config": {
            "use_lora": False,
            "learning_rate": 2e-5,
            "per_device_train_batch_size": 2,
            "gradient_accumulation_steps": 8,
            "num_train_epochs": 3,
            "max_seq_length": 512,
        },
    },
    "lightweight": {
        "label": "轻量微调",
        "desc": "小 batch、少 epoch，适合快速试验",
        "config": {
            "use_lora": True,
            "learning_rate": 2e-5,
            "per_device_train_batch_size": 2,
            "gradient_accumulation_steps": 4,
            "num_train_epochs": 1,
            "max_seq_length": 256,
            "lora_r": 8,
            "lora_alpha": 16,
        },
    },
    "qlora_4bit": {
        "label": "QLoRA 4bit",
        "desc": "4bit 量化 + LoRA，显存占用低，适合大模型微调",
        "config": {
            "use_lora": True,
            "quantization_bits": 4,
            "learning_rate": 2e-5,
            "per_device_train_batch_size": 4,
            "num_train_epochs": 3,
            "max_seq_length": 512,
            "lora_r": 64,
            "lora_alpha": 16,
            "eval_strategy": "steps",
            "eval_steps": 100,
            "save_steps": 500,
            "save_total_limit": 3,
            "gradient_checkpointing": True,
        },
    },
    "qlora_8bit": {
        "label": "QLoRA 8bit",
        "desc": "8bit 量化 + LoRA，显存占用适中",
        "config": {
            "use_lora": True,
            "quantization_bits": 8,
            "learning_rate": 2e-5,
            "per_device_train_batch_size": 4,
            "num_train_epochs": 3,
            "max_seq_length": 512,
            "lora_r": 32,
            "lora_alpha": 16,
            "eval_strategy": "steps",
            "eval_steps": 100,
            "save_steps": 500,
            "save_total_limit": 3,
        },
    },
    "custom": {
        "label": "自定义",
        "desc": "手动调整各参数",
        "config": {},
    },
}
