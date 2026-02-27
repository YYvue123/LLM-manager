"""
Mock 训练任务模拟器 - 后台异步模拟训练过程
"""
import asyncio
import json
import random
from datetime import datetime

class TrainingSimulator:
    _tasks: dict[int, asyncio.Task] = {}
    
    @classmethod
    async def run_task(cls, task_id: int, db_update_callback):
        """模拟训练过程"""
        try:
            await db_update_callback(task_id, {"status": "running", "progress": 0})
            
            # 模拟 20 步训练
            loss_history = []
            logs = []
            for step in range(1, 21):
                await asyncio.sleep(1)
                loss = 2.5 * (0.95 ** step) + random.uniform(0, 0.1)
                loss_history.append(round(loss, 4))
                progress = step * 5
                log_line = f"[{datetime.now().strftime('%H:%M:%S')}] Step {step}/20 - loss: {loss:.4f}\n"
                logs.append(log_line)
                await db_update_callback(task_id, {
                    "progress": progress,
                    "loss_history": json.dumps(loss_history),
                    "logs": "".join(logs)
                })
            
            await db_update_callback(task_id, {
                "status": "completed",
                "progress": 100,
                "created_model_id": task_id  # 模拟创建的模型ID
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
