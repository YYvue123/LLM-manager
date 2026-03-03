"""
训练脚本/命令生成器 - 根据模型、数据集、训练参数生成真实可执行的训练命令
对接 LMFlow / transformers / 自定义训练脚本时，仅需调整此模块
"""


def generate_training_script(
    *,
    task_id: int,
    model_path: str,
    model_name: str,
    dataset_path: str,
    output_dir: str,
    training_config: dict,
    gpu_count: int = 1,
    val_dataset_path: str | None = None,
) -> str:
    """
    生成训练脚本命令（LMFlow / HuggingFace 风格）
    真实场景下可替换为实际框架的启动命令
    """
    lr = training_config.get("learning_rate", 2e-5)
    batch = training_config.get("per_device_train_batch_size", 4)
    epochs = training_config.get("num_train_epochs", 3)
    max_seq = training_config.get("max_seq_length", 512)
    warmup = training_config.get("warmup_ratio", 0.03)
    scheduler = training_config.get("lr_scheduler_type", "cosine")
    grad_accum = training_config.get("gradient_accumulation_steps", 4)
    weight_decay = training_config.get("weight_decay", 0.01)
    seed = training_config.get("seed", 42)
    use_lora = training_config.get("use_lora", True)
    quantization_bits = int(training_config.get("quantization_bits", 0))
    lora_r = training_config.get("lora_r", 8)
    lora_alpha = training_config.get("lora_alpha", 16)
    lora_dropout = training_config.get("lora_dropout", 0.05)
    bf16 = training_config.get("bf16", True)
    fp16 = training_config.get("fp16", False)
    train_split = training_config.get("train_split_ratio", 1.0)

    # 评估与保存（HuggingFace 风格）
    eval_strategy = training_config.get("eval_strategy", "steps")
    eval_steps = int(training_config.get("eval_steps", 100))
    save_steps = int(training_config.get("save_steps", 500))
    save_total_limit = int(training_config.get("save_total_limit", 3))
    gradient_checkpointing = training_config.get("gradient_checkpointing", False)
    early_stopping_patience = int(training_config.get("early_stopping_patience", 0))
    early_stopping_metric = training_config.get("early_stopping_metric", "eval_loss")

    # 数据集划分：按文件指定验证集 或 自动划分比例
    if val_dataset_path:
        data_line = f'  --data_path "{dataset_path}" \\\n  --eval_data_path "{val_dataset_path}" \\'
    elif train_split < 1.0:
        data_line = f'  --data_path "{dataset_path}" \\\n  --train_split_ratio {train_split} \\'
    else:
        data_line = f'  --data_path "{dataset_path}" \\'

    # 精度
    if fp16:
        precision = "--fp16"
    elif bf16:
        precision = "--bf16"
    else:
        precision = ""

    # LoRA / QLoRA 参数
    lora_args = ""
    if use_lora:
        lora_args = f" --use_lora --lora_r {lora_r} --lora_alpha {lora_alpha} --lora_dropout {lora_dropout}"
        if quantization_bits in (4, 8):
            lora_args += f" --quantization_bits {quantization_bits}"

    # 评估与保存参数（HuggingFace Trainer 常用命名）
    eval_save_args = f" --evaluation_strategy {eval_strategy}"
    if eval_strategy == "steps" and eval_steps > 0:
        eval_save_args += f" --eval_steps {eval_steps}"
    eval_save_args += f" --save_steps {save_steps}"
    if save_total_limit > 0:
        eval_save_args += f" --save_total_limit {save_total_limit}"
    if gradient_checkpointing:
        eval_save_args += " --gradient_checkpointing True"
    # 早停：patience > 0 时启用 load_best_model_at_end 与 early_stopping
    if early_stopping_patience > 0:
        eval_save_args += " --load_best_model_at_end True"
        eval_save_args += f" --metric_for_best_model {early_stopping_metric}"
        eval_save_args += " --greater_is_better False"  # loss 类指标越小越好
        eval_save_args += f" --early_stopping_patience {early_stopping_patience}"

    cmd = f"""# 训练命令 - 任务 ID: {task_id}
# 模型: {model_name}
# 输出目录: {output_dir}

python scripts/train.py \\
  --model_name_or_path "{model_path}" \\
  {data_line}
  --output_dir "{output_dir}" \\
  --learning_rate {lr} \\
  --per_device_train_batch_size {batch} \\
  --gradient_accumulation_steps {grad_accum} \\
  --num_train_epochs {epochs} \\
  --max_seq_length {max_seq} \\
  --warmup_ratio {warmup} \\
  --lr_scheduler_type {scheduler} \\
  --weight_decay {weight_decay} \\
  --seed {seed} \\
  {precision.strip()}{lora_args} \\
  {eval_save_args.strip()} \\
  --num_gpus {gpu_count}

# 断点续训：在命令中增加 --resume_from_checkpoint "<output_dir>/checkpoint-<步数>"
# 选最佳步数：任务详情中会显示已保存的 checkpoint 步数及「最佳 eval 步数」，可据此选用对应 checkpoint 作为最终模型或续训起点
"""
    return cmd.strip()
