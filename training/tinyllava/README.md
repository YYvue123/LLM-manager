# TinyLLaVA training integration

P0 passed on 2026-09-08. P1 platform integration follows this baseline.

## Verified environment

Source: `/data/HxProject/TinyLLaVA_Factory` at the commit recorded in
`installation.json`, plus `factory-compat.patch` (missing PEFT attribute guard).
Environment: `/data/HxProject/envs/tinyllava_factory`.
The old training environment and the existing Xinference environment are preserved.

Python 3.10, torch 2.0.1+cu117, Transformers 4.40.1, DeepSpeed 0.14.0,
FlashAttention 2.5.7. Both RTX 4090 GPUs passed FlashAttention forward/backward;
`pip check` passed. The system CUDA toolkit remains 12.4. The official prebuilt
FlashAttention wheel was used, so this is not a validation of compiling arbitrary
CUDA extensions against the system toolkit.

`constraints.txt` limits dependency resolver backtracking against the old
Pydantic 1 environment; `requirements-lock.txt` records all installed versions.
Install the source checkout separately after installing the locked dependencies.
Apply the compatibility patch with `git apply --unidiff-zero` in the Factory checkout.

## P0 reproduction

```bash
source /data/HxProject/activate-training.sh
python /opt/llm-manager/training/tinyllava/verify_environment.py
RUN=/data/HxProject/training/runs/smoke-$(date -u +%Y%m%dT%H%M%SZ)
torchrun --standalone --nproc_per_node=1 /opt/llm-manager/training/tinyllava/smoke_train.py \
  --source /data/HxProject/TinyLLaVA-Qwen2-0.5B-SigLIP \
  --processor /data/HxProject/Tinyllava_vllm/vllm_models/tinyllava-qwen2-0.5b-llava-vllm/processor_config.json \
  --output "$RUN" --steps 10 --gpu 0
/data/HxProject/Tinyllava_vllm/.venv/bin/python /opt/llm-manager/training/tinyllava/export_vllm.py \
  --source "$RUN/merged" --output "$RUN/serving"
/data/HxProject/Tinyllava_vllm/.venv/bin/python /opt/llm-manager/training/tinyllava/verify_vllm.py \
  --run "$RUN" --gpu 1
```

Check that the selected GPUs are free before running. The activation script sets
cache/temp paths under `/data` and `NCCL_P2P_DISABLE=1`, `NCCL_IB_DISABLE=1` for the
4090 / Accelerate combination. This P0 script supports one training process only.
Use non-reentrant gradient checkpointing and `ddp_find_unused_parameters=False`.
The vLLM verification process adds its own environment bin directory to PATH.

The smoke test creates 20 synthetic solid-color images and trains for 10 optimizer
steps. It verifies supervised tokens, finite loss, an actual LoRA parameter update,
checkpoint/adapter saving, full-model export, reload, and matching vLLM generation.
It is not a business dataset or a model-quality benchmark. It uses torchrun and the
Factory trainer, not a validated multi-GPU ZeRO training run.

See `p0-report.json` for measured results. Peak training memory was approximately
3.9 GiB; this is only this smoke configuration. The original model files are never
overwritten. Outputs and failed attempts remain under `/data/HxProject/training/runs/`.
The merged model references local component assets in its run directory; archive
that complete run until portable artifact packaging is implemented.

## P1 平台接入

真实任务 worker 与运行说明见 [P1 操作说明](../../docs/tinyllava-p1-operations.md)，验收数据见 `p1-report.json`。

## P2 产物部署

自动导出、独立版本注册和图文推理见 [P2 操作说明](../../docs/tinyllava-p2-operations.md)，验收数据见 `p2-report.json`。
