"""
训练任务模拟器 - 模拟真实训练流程（不真正执行脚本）
- 生成真实风格的 loss、metrics 并入库
- 创建模拟的 adapter 权重文件
- 结构便于后续切换为真实 LMFlow/MLflow 数据源
"""
import asyncio
import json
import math
import os
from datetime import datetime
from pathlib import Path

from app.database import async_session
from app.config import settings

# 模拟时最大步数（与用户配置的 save_steps/eval_steps 一致使用，无额外缩短逻辑）
MAX_SIM_STEPS = 600
# 每步休眠（秒），步数多时用较短间隔以免单任务过长
SIM_SLEEP_PER_STEP = 0.08


def _simulate_loss(step: int, total_steps: int, initial_loss: float = 2.5) -> float:
    """模拟真实训练 loss 曲线：指数衰减 + 小幅波动"""
    progress = step / max(total_steps, 1)
    decay = 0.95 ** step
    base = initial_loss * decay
    # 小幅波动，后期更平稳
    noise = 0.05 * (1 - progress) + 0.02 * progress
    return base + noise * (0.5 - (step % 10) / 20)


def _simulate_lr(step: int, total_steps: int, lr: float, warmup_ratio: float = 0.03) -> float:
    """模拟学习率调度（cosine warmup + decay）"""
    warmup_steps = int(total_steps * warmup_ratio)
    if step <= warmup_steps:
        return lr * step / max(warmup_steps, 1)
    progress = (step - warmup_steps) / max(total_steps - warmup_steps, 1)
    return lr * 0.5 * (1 + math.cos(math.pi * progress))


def _create_fake_adapter_files(output_dir: str) -> None:
    """创建模拟的 LoRA adapter 权重文件（占位，便于真实场景替换）"""
    path = Path(output_dir)
    path.mkdir(parents=True, exist_ok=True)
    adapter_config = {
        "base_model_name_or_path": "placeholder",
        "lora_r": 8,
        "lora_alpha": 16,
        "lora_dropout": 0.05,
        "r": 8,
        "lora_alpha": 16,
    }
    (path / "adapter_config.json").write_text(json.dumps(adapter_config, indent=2, ensure_ascii=False))
    # 模拟 safetensors 文件头（最小有效格式）
    (path / "adapter_model.safetensors").write_bytes(b"\x00" * 128)
    (path / "README.md").write_text("# 模拟微调权重\n\n真实场景下此处为 LoRA adapter 权重文件。\n", encoding="utf-8")


def _create_checkpoint_dir(output_base: str, step: int, train_loss: float, eval_loss: float | None) -> None:
    """模拟在指定步数保存 checkpoint：创建 checkpoint-{step} 目录及 meta 文件，便于断点续训/选最佳步数"""
    path = Path(output_base) / f"checkpoint-{step}"
    path.mkdir(parents=True, exist_ok=True)
    meta = {"step": step, "train_loss": train_loss, "eval_loss": eval_loss}
    (path / "checkpoint_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    (path / "README.md").write_text(
        f"# Checkpoint Step {step}\n\n断点续训时使用: `--resume_from_checkpoint {path.name}`\n",
        encoding="utf-8",
    )


class TrainingSimulator:
    _tasks: dict[int, asyncio.Task] = {}

    @classmethod
    async def run_task(cls, task_id: int, db_update_callback):
        """模拟训练过程：真实风格 loss/metrics，模拟 adapter 文件"""
        try:
            async with async_session() as db:
                from sqlalchemy import select
                from app.models import Task, Dataset, BaseModel as BaseModelRecord, FinetunedModel

                r = await db.execute(select(Task).where(Task.id == task_id))
                t = r.scalar_one_or_none()
                if not t:
                    return
                tc = {}
                try:
                    tc = json.loads(t.training_config or "{}")
                except Exception:
                    pass
                epochs = int(tc.get("num_train_epochs", 3))
                batch = int(tc.get("per_device_train_batch_size", 4))
                grad_accum = int(tc.get("gradient_accumulation_steps", 4))
                lr = float(tc.get("learning_rate", 2e-5))
                warmup_ratio = float(tc.get("warmup_ratio", 0.03))
                eval_strategy = tc.get("eval_strategy", "steps")
                eval_steps = max(1, int(tc.get("eval_steps", 100)))
                early_stopping_patience = int(tc.get("early_stopping_patience", 0))
                early_stopping_metric = tc.get("early_stopping_metric", "eval_loss")
                save_steps = max(1, int(tc.get("save_steps", 500)))
                save_total_limit = int(tc.get("save_total_limit", 3))
                # 假设每 epoch 约 100 步（简化）
                steps_per_epoch = 100
                total_steps = int(epochs * steps_per_epoch)
                # 模拟步数：至少跑满 MAX_SIM_STEPS（如 600），以便看到完整曲线与 checkpoint；若配置总步数更大则取 min 避免过长
                max_sim_steps = min(max(total_steps, MAX_SIM_STEPS), MAX_SIM_STEPS)
                # 评估间隔：完全按用户配置
                if eval_strategy == "no":
                    eval_interval = total_steps + 1
                elif eval_strategy == "epoch":
                    eval_interval = steps_per_epoch
                else:
                    eval_interval = eval_steps

            await db_update_callback(task_id, {"status": "running", "progress": 0})

            loss_history = []
            mlflow_metrics = {"steps": [], "train_loss": [], "eval_loss": [], "learning_rate": []}
            logs = []
            best_eval = None
            best_eval_step = None  # 验证集指标最优的步数（用于选最佳 checkpoint）
            no_improve_count = 0
            checkpoint_steps_list = []  # 已保存的 checkpoint 步数（受 save_total_limit 限制）
            output_dir = os.path.join(settings.MODELS_DIR, f"task_{task_id}")

            for step in range(1, max_sim_steps + 1):
                await asyncio.sleep(SIM_SLEEP_PER_STEP)
                train_loss = _simulate_loss(step, total_steps)
                # 按 eval_interval 决定是否在本步做评估
                do_eval = (eval_interval <= total_steps) and (step % eval_interval == 0 or step == total_steps)
                eval_loss = None
                if do_eval:
                    # 模拟 eval：略低于 train_loss，并加小幅周期性波动便于演示早停（前几次评估呈小幅上升，易触发 patience）
                    raw_eval = train_loss * (0.95 + (step % 5) * 0.02)
                    bump = 0.08 * (1 + (step // max(eval_interval, 1)) % 3) if early_stopping_patience > 0 else 0
                    eval_loss = raw_eval + bump
                current_lr = _simulate_lr(step, total_steps, lr, warmup_ratio)

                loss_history.append(round(train_loss, 4))
                mlflow_metrics["steps"].append(step)
                mlflow_metrics["train_loss"].append(round(train_loss, 4))
                mlflow_metrics["learning_rate"].append(round(current_lr, 8))
                if eval_loss is not None:
                    mlflow_metrics["eval_loss"].append({"step": step, "value": round(eval_loss, 4)})
                    if best_eval is None or eval_loss < best_eval:
                        best_eval = eval_loss
                        best_eval_step = step
                        no_improve_count = 0
                    else:
                        no_improve_count += 1
                    # 早停：监控指标无提升则计数，达到 patience 则提前结束
                    if early_stopping_patience > 0 and no_improve_count >= early_stopping_patience:
                        log_line = (
                            f"[{datetime.now().strftime('%H:%M:%S')}] Early stopping at step {step} "
                            f"(no improvement for {early_stopping_patience} evaluation(s))\n"
                        )
                        logs.append(log_line)
                        await db_update_callback(task_id, {
                            "progress": min(100, int(step / total_steps * 100)),
                            "loss_history": json.dumps(loss_history),
                            "mlflow_metrics": json.dumps(mlflow_metrics),
                            "logs": "".join(logs),
                            "checkpoint_steps": json.dumps(checkpoint_steps_list),
                            "best_checkpoint_step": best_eval_step,
                            "early_stopped_at_step": step,
                        })
                        try:
                            _create_fake_adapter_files(output_dir)
                        except Exception:
                            pass
                        await db_update_callback(task_id, {
                            "status": "completed",
                            "progress": 100,
                            "mlflow_metrics": json.dumps(mlflow_metrics),
                        })
                        return

                # 定期保存：每 save_steps 步保存一次（与真实训练一致）
                if step % save_steps == 0:
                    try:
                        _create_checkpoint_dir(output_dir, step, train_loss, eval_loss if eval_loss is not None else train_loss)
                        checkpoint_steps_list.append(step)
                        if save_total_limit > 0:
                            checkpoint_steps_list[:] = checkpoint_steps_list[-save_total_limit:]
                    except Exception:
                        pass

                progress = min(100, int(step / total_steps * 100))
                log_line = (
                    f"[{datetime.now().strftime('%H:%M:%S')}] Step {step}/{total_steps} "
                    f"- loss: {train_loss:.4f} - lr: {current_lr:.2e}\n"
                )
                logs.append(log_line)

                await db_update_callback(task_id, {
                    "progress": progress,
                    "loss_history": json.dumps(loss_history),
                    "mlflow_metrics": json.dumps(mlflow_metrics),
                    "logs": "".join(logs),
                })

            # 训练完成：创建模拟 adapter 文件，并写入最佳步数说明
            try:
                _create_fake_adapter_files(output_dir)
                if best_eval_step is not None:
                    (Path(output_dir) / "best_checkpoint_step.txt").write_text(
                        str(best_eval_step), encoding="utf-8"
                    )
            except Exception:
                pass

            await db_update_callback(task_id, {
                "status": "completed",
                "progress": 100,
                "mlflow_metrics": json.dumps(mlflow_metrics),
                "checkpoint_steps": json.dumps(checkpoint_steps_list),
                "best_checkpoint_step": best_eval_step,
            })

        except asyncio.CancelledError:
            await db_update_callback(task_id, {"status": "failed", "error_message": "用户终止训练"})
        except Exception as e:
            await db_update_callback(task_id, {"status": "failed", "error_message": str(e)})

    @classmethod
    def start_task(cls, task_id: int, db_update_callback):
        task = asyncio.create_task(cls.run_task(task_id, db_update_callback))
        cls._tasks[task_id] = task
        return task

    @classmethod
    def stop_task(cls, task_id: int):
        if task_id in cls._tasks:
            cls._tasks[task_id].cancel()
            del cls._tasks[task_id]
            return True
        return False
