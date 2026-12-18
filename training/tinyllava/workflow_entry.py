"""Train with the current TinyLLaVA Factory SFT workflow and publish a merged checkpoint.

The platform worker still records progress in ``output/events.jsonl`` and accepts a run
only when ``output/report.json`` says the merged checkpoint reloaded.
"""
import argparse
import gc
import json
import math
import os
import shutil
import sys
from pathlib import Path


_SIDECARS = (
    "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
    "added_tokens.json", "vocab.json", "merges.txt", "tokenizer.model",
    "chat_template.jinja", "preprocessor_config.json", "processor_config.json",
    "generation_config.json",
)


def _events(path):
    from transformers import TrainerCallback

    class EventLog(TrainerCallback):
        def __init__(self):
            self.path = Path(path)

        def _write(self, payload):
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(payload) + "\n")

        def on_log(self, args, state, control, logs=None, **kwargs):
            if not state.is_world_process_zero or not logs:
                return
            event = {"step": state.global_step, "total_steps": state.max_steps}
            for key, value in logs.items():
                if hasattr(value, "item"):
                    value = value.item()
                if isinstance(value, (int, float, str)) or value is None:
                    event[key] = value
            if "loss" in event and not math.isfinite(event["loss"]):
                raise RuntimeError("Non-finite training loss")
            self._write(event)

        def on_train_end(self, args, state, control, **kwargs):
            if state.is_world_process_zero:
                self._write({
                    "stage": "finalizing",
                    "step": state.global_step,
                    "total_steps": state.max_steps,
                })

    return EventLog()


def _install_runtime_hooks(spec, validation, events_path):
    callbacks = [_events(events_path)]
    patience = spec["training"].get("early_stopping_patience") or 0
    if validation and patience:
        from transformers import EarlyStoppingCallback
        callbacks.append(EarlyStoppingCallback(
            early_stopping_patience=patience,
            early_stopping_threshold=spec["training"].get("early_stopping_threshold") or 0.0,
        ))
    import tinyllava.train.algorithms.sft_trainer as trainer_mod
    base = trainer_mod.TinyLlavaTrainer

    class RecordingTrainer(base):
        def __init__(self, *args, **kwargs):
            existing = list(kwargs.pop("callbacks", None) or [])
            kwargs["callbacks"] = existing + callbacks
            super().__init__(*args, **kwargs)

    trainer_mod.TinyLlavaTrainer = RecordingTrainer
    if not validation:
        return
    import tinyllava.data.dataset as data_mod
    original = data_mod.make_supervised_data_module

    def wrapped(processor, data_args):
        from copy import copy
        module = original(processor, data_args)
        val_args = copy(data_args)
        val_args.dataset_name_or_path = validation["dataset_name_or_path"]
        val_args.image_folder = validation["image_folder"]
        module["eval_dataset"] = data_mod.ProcessorSFTDataset(
            dataset=data_mod.load_training_dataset(val_args),
            processor=processor,
            data_args=val_args,
        )
        return module

    data_mod.make_supervised_data_module = wrapped


def _barrier():
    import torch
    world = int(os.environ.get("WORLD_SIZE", "1"))
    if world > 1 and torch.distributed.is_available() and torch.distributed.is_initialized():
        torch.distributed.barrier()


def _copy_sidecars(*sources, dest):
    dest.mkdir(parents=True, exist_ok=True)
    for source in sources:
        source = Path(source)
        if not source.is_dir():
            continue
        for name in _SIDECARS:
            src = source / name
            target = dest / name
            if src.is_file() and not target.exists():
                shutil.copy2(src, target)


def _saved_tensor(folder):
    from safetensors import safe_open
    index = Path(folder) / "model.safetensors.index.json"
    if index.is_file():
        name, filename = next(iter(json.loads(index.read_text())["weight_map"].items()))
        path = Path(folder) / filename
    else:
        path = Path(folder) / "model.safetensors"
        with safe_open(path, framework="pt") as handle:
            name = next(iter(handle.keys()))
            return name, handle.get_tensor(name)
    with safe_open(path, framework="pt") as handle:
        return name, handle.get_tensor(name)


def _matches(saved_name, saved, model):
    import torch
    loaded = model.state_dict()[saved_name].detach().cpu()
    return torch.equal(saved, loaded.to(dtype=saved.dtype))


def _generate(model, merged, spec):
    samples = json.loads((Path(spec["dataset_dir"]) / "train.json").read_text(encoding="utf-8"))
    prompt = samples[0]["conversations"][0]["value"]
    text = ""
    try:
        import torch
        from PIL import Image
        from transformers import AutoProcessor
        processor = AutoProcessor.from_pretrained(merged, local_files_only=True)
        image = None
        if samples[0].get("image"):
            with Image.open(Path(spec["dataset_dir"]) / samples[0]["image"]) as opened:
                image = opened.convert("RGB")
        inputs = processor(text=prompt, images=image, return_tensors="pt")
        device = next(model.parameters()).device
        moved = {}
        for key, value in inputs.items():
            if hasattr(value, "to"):
                value = value.to(device)
                if key == "pixel_values" and value.is_floating_point():
                    value = value.to(dtype=torch.bfloat16)
            moved[key] = value
        model.eval()
        with torch.no_grad():
            output = model.generate(**moved, max_new_tokens=24, do_sample=False)
        text = processor.batch_decode(output, skip_special_tokens=True)[0]
    except Exception as exc:
        print(f"Native generation probe skipped: {exc}", flush=True)
    return prompt, text, len(samples)


def _publish(spec, adapter, merged):
    import torch
    from tinyllava.model import TinyLlavaForConditionalGeneration
    recipe = spec["training"]["training_recipe"]
    merged.mkdir(parents=True, exist_ok=False)
    if recipe == "common":
        shutil.copytree(adapter, merged, dirs_exist_ok=True, ignore=shutil.ignore_patterns(
            "checkpoint-*", "trainer_state.json", "training_args.bin", "running_log.txt"))
        saved_name, saved = _saved_tensor(adapter)
        model = TinyLlavaForConditionalGeneration.from_pretrained(
            merged, torch_dtype=torch.bfloat16, local_files_only=True)
        matches = _matches(saved_name, saved, model)
    else:
        base = TinyLlavaForConditionalGeneration.from_pretrained(
            spec["source"], torch_dtype=torch.bfloat16, local_files_only=True, low_cpu_mem_usage=True)
        from peft import PeftModel
        model = PeftModel.from_pretrained(base, adapter).merge_and_unload()
        saved_name, saved = next(
            (name, parameter.detach().cpu().clone())
            for name, parameter in model.named_parameters() if parameter.ndim >= 1
        )
        if getattr(model.config, "tokenizer_name_or_path", None) is not None:
            model.config.tokenizer_name_or_path = str(merged)
        model.save_pretrained(merged, safe_serialization=True)
        _copy_sidecars(adapter, spec["source"], dest=merged)
        del model
        gc.collect()
        model = TinyLlavaForConditionalGeneration.from_pretrained(
            merged, torch_dtype=torch.bfloat16, local_files_only=True)
        matches = _matches(saved_name, saved, model)
    prompt, text, sample_count = _generate(model, merged, spec)
    del model
    gc.collect()
    report = {
        "status": "passed" if matches else "failed",
        "native_reload_matches": bool(matches),
        "merged_path": str(merged),
        "source": spec["source"],
        "sample_count": sample_count,
        "native_prompt": prompt,
        "native_generation": text,
    }
    (Path(spec["output"]) / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    if not matches:
        raise RuntimeError("Merged checkpoint did not reload the saved weights")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    spec = json.loads(args.config.read_text(encoding="utf-8"))
    ascend = spec.get("vendor") == "ascend"
    if ascend:
        import torch
        import torch_npu  # noqa: F401
        torch.npu.set_device(int(os.environ.get("LOCAL_RANK", "0")))
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from factory_launch import build_workflow_config
    factory_root = Path(os.environ["TINYLLAVA_FACTORY_ROOT"])
    cache = os.environ.get("HF_HOME")
    sample_count = len(json.loads((Path(spec["dataset_dir"]) / "train.json").read_text(encoding="utf-8")))
    config = build_workflow_config(
        spec, factory_root,
        cache_dir=str(Path(cache) / "datasets") if cache else None,
        sample_count=sample_count,
        world_size=int(os.environ.get("WORLD_SIZE", "1")))
    template = Path(config["model"]["chat_template_path"])
    if not template.is_file():
        raise FileNotFoundError(f"未找到对话模板：{template}")
    validation = config.pop("validation", None)
    output = Path(spec["output"])
    _install_runtime_hooks(spec, validation, output / "events.jsonl")
    from tinyllava.train.algorithms.sft import run
    run(config)
    gc.collect()
    import torch
    if ascend and hasattr(torch, "npu"):
        torch.npu.empty_cache()
    elif torch.cuda.is_available():
        torch.cuda.empty_cache()
    _barrier()
    if int(os.environ.get("RANK", "0")) != 0:
        _barrier()
        return
    try:
        _publish(spec, output / "adapter", output / "merged")
    finally:
        _barrier()


if __name__ == "__main__":
    main()
