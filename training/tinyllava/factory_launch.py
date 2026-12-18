"""Choose the TinyLLaVA training entry from the checkout that is actually installed.

The NVIDIA deployment still calls ``train_entry.py`` against Factory revisions that
expose ``tinyllava.training_recipe``. The Ascend checkout on ``develop`` removed
that package and trains through a resolved YAML stage (``algorithm: sft``).
"""
import math
import os
from pathlib import Path


_TEMPLATES = {
    "qwen2_base": "configs/chat_templates/qwen2_base_legacy.jinja",
    "pretrain": "configs/chat_templates/pretrain_legacy.jinja",
}


def resolve_factory_root(hxproject_root, configured="", fallback=None):
    """Prefer the HxProject deploy path, then an existing checkout."""
    if str(configured or "").strip():
        return Path(configured).expanduser()
    preferred = Path(hxproject_root).expanduser() / "TinyLLaVA_Factory"
    if preferred.exists():
        return preferred
    candidate = Path(fallback) if fallback is not None else Path("/root/TinyLLaVA_Factory")
    if candidate.exists():
        return candidate
    return preferred


def detect_factory_api(root):
    """Return ``legacy`` when the old recipe package exists, otherwise ``workflow``."""
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"未找到 TinyLLaVA Factory：{root}")
    if (root / "tinyllava" / "training_recipe").is_dir():
        return "legacy"
    workflow = root / "tinyllava" / "train" / "workflow.py"
    training = root / "tinyllava" / "hparams" / "training.py"
    if workflow.is_file() and training.is_file():
        return "workflow"
    raise FileNotFoundError(f"无法识别 TinyLLaVA 训练接口：{root}")


def discover_ascend_python(factory_root):
    """Use the newest interpreter prepared under the Factory checkout."""
    venvs = Path(factory_root) / ".runtime" / "venvs"
    if not venvs.is_dir():
        return None
    candidates = [
        path for path in venvs.glob("*/bin/python")
        if path.is_file() and os.access(path, os.X_OK)
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return str(candidates[0])


def training_command(*, api, python, repo, config_path, nproc):
    """Build the worker command. Legacy NVIDIA launches stay on torchrun."""
    script = Path(repo) / "training" / "tinyllava" / (
        "train_entry.py" if api == "legacy" else "workflow_entry.py"
    )
    config = str(config_path)
    if api == "legacy" or int(nproc) > 1:
        return [
            python, "-m", "torch.distributed.run", "--standalone",
            f"--nproc_per_node={int(nproc)}", str(script), "--config", config,
        ]
    return [python, str(script), "--config", config]


def pythonpath_update(api, factory_root, current):
    """The new checkout is imported from source; the legacy env already installs it."""
    if api != "workflow":
        return {}
    parts = [str(Path(factory_root))]
    if current:
        parts.append(current)
    return {"PYTHONPATH": os.pathsep.join(parts)}


def _tune_type(value):
    return "lora" if value == "qlora" else value


def _warmup_steps(cfg, sample_count, world_size):
    """Factory 2bc4908 accepts warmup_steps and dropped warmup_ratio."""
    if cfg.get("max_steps", -1) > 0:
        total = cfg["max_steps"]
    elif sample_count:
        micro = cfg["per_device_train_batch_size"] * cfg["gradient_accumulation_steps"] * max(1, world_size)
        total = math.ceil(sample_count / micro) * cfg["num_train_epochs"]
    else:
        return None
    return max(0, math.ceil(cfg["warmup_ratio"] * total))


def build_workflow_config(spec, factory_root, cache_dir=None, sample_count=None, world_size=1):
    """Translate a platform task spec into one resolved SFT stage."""
    cfg = spec["training"]
    recipe = cfg["training_recipe"]
    if recipe == "qlora_int8":
        strategy = "lora_int8"
    elif recipe == "lora":
        strategy = "lora"
    else:
        strategy = "common"
    template = _TEMPLATES[cfg.get("conv_version", "qwen2_base")]
    ascend = spec.get("vendor") == "ascend"
    eval_strategy = cfg.get("evaluation_strategy", "no")
    if not spec.get("validation_dir"):
        eval_strategy = "no"
    model = {
        "pretrained_model_name_or_path": spec["source"],
        "model_max_length": cfg["model_max_length"],
        "tokenizer_use_fast": True,
        "tokenizer_padding_side": "right",
        "chat_template_path": str(Path(factory_root) / template),
    }
    if ascend:
        model["attn_implementation"] = "eager"
    if cache_dir:
        model["cache_dir"] = cache_dir
    training = {
        "output_dir": str(Path(spec["output"]) / "adapter"),
        "precision": "bf16" if cfg.get("bf16", True) else "fp16",
        "optim": cfg["optim"],
        "per_device_train_batch_size": cfg["per_device_train_batch_size"],
        "gradient_accumulation_steps": cfg["gradient_accumulation_steps"],
        "num_train_epochs": cfg["num_train_epochs"],
        "learning_rate": cfg["learning_rate"],
        "weight_decay": cfg["weight_decay"],
        "lr_scheduler_type": cfg["lr_scheduler_type"],
        "gradient_checkpointing": cfg["gradient_checkpointing"],
        "gradient_checkpointing_kwargs": {"use_reentrant": False},
        "remove_unused_columns": False,
        "dataloader_num_workers": 0,
        "eval_strategy": eval_strategy,
        "save_strategy": cfg["save_strategy"],
        "save_steps": cfg["save_steps"],
        "save_total_limit": cfg["save_total_limit"],
        "logging_steps": 1,
        "logging_first_step": True,
        "report_to": "none",
        "seed": cfg["seed"],
        "data_seed": cfg["seed"],
        "ddp_find_unused_parameters": False,
        "tuning": {
            "strategy": strategy,
            "tune_type_llm": _tune_type(cfg["tune_type_llm"]),
            "tune_type_vision_tower": cfg["tune_type_vision_tower"],
            "tune_type_connector": cfg["tune_type_connector"],
            "peft": {},
        },
    }
    if cfg.get("max_steps", -1) > 0:
        training["max_steps"] = cfg["max_steps"]
    warmup = _warmup_steps(cfg, sample_count, world_size)
    if warmup is not None:
        training["warmup_steps"] = warmup
    if strategy != "common":
        training["tuning"]["peft"] = {
            "r": cfg["lora_r"],
            "lora_alpha": cfg["lora_alpha"],
            "lora_dropout": cfg["lora_dropout"],
            "bias": cfg["lora_bias"],
        }
    if eval_strategy != "no":
        training["eval_steps"] = cfg["eval_steps"]
        training["per_device_eval_batch_size"] = cfg["per_device_eval_batch_size"]
        training["load_best_model_at_end"] = bool(cfg.get("load_best_model_at_end"))
        if training["load_best_model_at_end"]:
            training["metric_for_best_model"] = "eval_loss"
            training["greater_is_better"] = False
    if spec.get("resume_from_checkpoint"):
        training["resume_from_checkpoint"] = spec["resume_from_checkpoint"]
    if ascend:
        training["tf32"] = False
        training["dataloader_pin_memory"] = False
    config = {
        "algorithm": "sft",
        "model": model,
        "data": {
            "dataset_name_or_path": str(Path(spec["dataset_dir"]) / "train.json"),
            "image_folder": spec["dataset_dir"],
            "dataset_adapter": "llava_legacy",
        },
        "training": training,
    }
    if cache_dir:
        config["data"]["cache_dir"] = cache_dir
    if eval_strategy != "no":
        config["validation"] = {
            "dataset_name_or_path": str(Path(spec["validation_dir"]) / "train.json"),
            "image_folder": spec["validation_dir"],
        }
    return config
