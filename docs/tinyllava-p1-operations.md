# TinyLLaVA P1 运行说明

2026-09-08：真实单卡训练已部署。P2 后续已完成，当前产物注册和图文推理行为见 [P2 操作说明](tinyllava-p2-operations.md)。服务运行账户为 `llm`，代码在 Ubuntu `/opt/llm-manager` 修改并提交 GitHub。

## 当前可用范围

- 原始 TinyLLaVA-Qwen2-0.5B-SigLIP；平台中的对应 vLLM 基础模型记录会显式映射到原始训练权重。
- 一张 RTX 4090、BF16、Batch 1、长度 1024、LoRA r=8/alpha=16，冻结视觉塔，训练连接器。
- 可调整学习率、梯度累积、轮数、保存间隔等已校验参数。API 的 `max_steps` 可用于短任务验收，默认 -1 按轮数训练。
- ZIP 图文数据上传、数据库持久化排队、真实 loss/进度/日志、取消、独立重试批次、checkpoint 下载。
- 新任务走独立 worker。历史任务返回 `training_backend=simulated`，不会被 worker 重新执行。

尚未开放验证集、早停、断点恢复、3B、双卡、QLoRA、全量训练及继续微调。重试从原始配置重新训练，不能当作断点续训。

P1 的 `completed` 表示训练、合并保存及原生模型重载校验通过。P1 验收时不会自动创建可部署模型记录；现已由 P2 补齐独立 serving 版本注册、导出失败重试和平台图文推理界面。不能把原始 adapter 直接部署到 vLLM。

## 页面操作

1. 数据集页面上传 ZIP（最大 512 MiB），根目录包含 `train.json` 与 `images/`。
2. 新建训练任务，选择已验证的 0.5B 基础模型和 Ubuntu 节点。选择一张 GPU，或留空由 worker 选择空闲卡。
3. 使用 TinyLLaVA 预设提交。GPU 不可用时保持排队；指定卡不会被静默替换。
4. 查看任务详情中的真实日志、loss、批次和 checkpoint；可取消排队或运行中的任务。

`train.json` 示例：

```json
[{"id":"sample-1","image":"images/1.png","conversations":[
  {"from":"human","value":"<image>\n请描述图片。"},
  {"from":"gpt","value":"图片中有一辆汽车。"}
]}]
```

要求 ID 唯一、human/gpt 交替、第一条 human 中恰有一个 `<image>`，图片路径在 `images/` 下。ZIP 解包限制 2 GiB、20000 个成员、10000 个样本；拒绝路径穿越、符号链接及重复路径。训练进程逐图解码校验，并检查截断后仍有有效监督标签。每次运行复制 ZIP、记录 SHA256，再解包为独立快照；后续删除原上传文件不会影响已开始运行的快照。

## 部署与进程管理

环境配置（backend/.env）：

```dotenv
TRAINING_BACKEND=tinyllava
TRAINING_NODE_HOST=yunhao
TRAINING_RUNS_ROOT=/data/HxProject/training/platform
TRAINING_DATA_ROOT=/data/HxProject/training/uploads
TINYLLAVA_TRAIN_PYTHON=/data/HxProject/envs/tinyllava_factory/bin/python
```

`TRAINING_NODE_HOST` 必须与本机 ComputeNode.host 一致。本次节点 id=3、host=yunhao；不支持通过选择其他节点实现远程执行。

```bash
sudo install -d -o llm -g llm -m 2775 /data/HxProject/training/platform /data/HxProject/training/platform/tmp /data/HxProject/training/uploads
sudo cp deploy/llm-training-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now llm-training-worker
systemctl status llm-training-worker
journalctl -u llm-training-worker -n 100 --no-pager
```

启用真实模式前应备份数据库与 backend/.env，配置上述路径，再重启后端。当前后端另有 `/etc/systemd/system/llm-backend.service.d/training-tmp.conf`，将 TMPDIR 指向数据盘，避免上传临时文件填满根分区。首次启用的备份为 `/data/HxProject/backups/p1-20260908-103913/`，其中配置文件仅管理员可读。新增表 `training_runs` 由现有 `init_db()` 创建，历史 Task 行不改写。

worker 必须由 systemd 管理，`KillMode=control-group` 会在停止或崩溃重启时清理子进程。启动时核对 PID 的 Linux start-time；仍发现相同身份的子进程时拒绝重复启动。异常中断的批次标记失败，保留文件；不自动重跑。不要在已有 worker 外手工重复运行训练。

GPU 独占通过本机文件锁保护，运行批次同时记录 GPU/PID/心跳。部署入口使用相同的锁保护启动过程；worker 在锁内检查真实 nvidia-smi 显存和计算进程。锁在整个训练、保存、重载过程中持续持有。锁只协调本机平台进程，直接从平台外启动的程序仍由实际 GPU 预检识别。

## 目录与接口

运行目录：`/data/HxProject/training/platform/<task_id>/<attempt>/`

- `dataset.zip`、`dataset/`：输入快照。
- `config.json`、`manifest.json`：实际参数、数据 SHA256 和安装版本。
- `stdout.log`：完整日志；任务详情保留最后 64 KiB。
- `output/events.jsonl`：真实指标；worker 增量读取。
- `output/adapter/checkpoint-*`、`output/merged/`、`output/report.json`：原始产物和重载校验。

API 继续使用 task:create/task:stop/task:view；上传使用 dataset:create。新增 `GET /api/tasks/{id}/runs` 与 `GET /api/tasks/{id}/runs/{run_id}/logs?offset=0`，后者每次最多返回 64 KiB 和 next_offset，均检查 task:view 与数据范围。真实任务保留审计记录，暂不支持删除整个任务；checkpoint 下载只在批次结束后开放，使用数据盘临时 ZIP，响应完成后清理。

## 验收与后续

验收记录见 `training/tinyllava/p1-report.json`。真实 GPU 验收使用 P0 合成色块数据，仅证明执行链路，不能代表业务效果。任务列表中保留名称带 `P1` 的验收任务和数据集。

```bash
cd /opt/llm-manager/backend
.venv/bin/python -m unittest discover -s tests -v
cd ../frontend
npm run collect-permissions
npm run build
```

P2 已完成上述 serving 版本注册、导出重试及图文推理页面，见 P2 操作说明；下一阶段为 P3。
