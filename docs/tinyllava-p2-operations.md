# TinyLLaVA P2：训练产物到图文推理

P2 已完成真实服务器验收。环境、单卡训练范围和 ZIP 数据格式继续沿用 [P1 操作说明](tinyllava-p1-operations.md)。验收使用合成色块数据，只验证工程链路，不代表业务训练效果。

## 使用流程

1. 新建 0.5B 单卡 LoRA 任务。训练完成、合并模型重载通过后，worker 自动提交导出任务。
2. 任务列表和详情分别展示训练状态与导出状态：`pending → converting → verifying → completed`。
3. vLLM 与原生模型对同一图文样本的贪心生成一致后，才创建微调模型记录。注册不会自动占卡部署。
4. 在模型管理中部署新版本，选择 GPU；部署完成后打开“推理测试”，输入问题并选择图片。
5. 导出失败时，在任务详情点“重试导出（不重新训练）”。新导出批次有独立目录，原训练批次与旧文件均保留。

已经完成的 P1 任务不会被批量自动补导出，可在详情点击“导出推理模型”。部署中的模型必须先停止部署再删除记录；删除记录保留训练文件，并允许重新导出注册。

## 版本与文件

新增 `training_exports` 表记录独立导出批次、状态、PID、启动时间、心跳、错误阶段和已注册模型 ID。成功注册时，模型记录、导出状态和任务的模型关联在同一数据库事务中提交。重复提交导出请求复用已有排队/运行/完成结果；失败重试生成新批次。

目录为 `.../platform/<task>/<training_attempt>/exports/<export_attempt>/`：

- `serving/`：转换后的完整 vLLM 权重与 processor。
- `verification.json`：原生与 vLLM 图文生成对照。
- `register.json`：该版本的 Xinference 定义。
- `artifact.json`：源运行、导出批次、数据 hash、原生路径及准确部署配置。
- `stdout.log`：转换与验证日志；API 按 offset 每次最多返回 64 KiB。

模型 UID 形如 `tinyllava-qwen2-task-9-run-6`，兼容现有 Xinference 的 TinyLLaVA 分流前缀，并包含独立任务/运行编号。模型路径指向当前导出的 serving 目录，不通过名称推测旧权重位置。部署时核对 manifest；除 GPU 选择外，不接受与已验证配置不一致的部署信息。

原始 adapter、merged 与 serving 文件分开保留。模型大小按实际 serving safetensors 字节统计。重试导出不会覆盖旧目录，也不会增加训练 attempt。

## 推理适配

`training/tinyllava/deploy_serving.py` 复用现有注册辅助函数，通过 Xinference SDK 启动新版本，等待服务就绪并传回启动错误。启动失败会 terminate 该 UID，后端再按 nvidia-smi 核对显存/计算进程；确认释放后才把 GPU 标为空闲。部署请求在后端线程中执行，前端等待上限 6 分钟。

新模型的 HF、vLLM、FlashInfer 等缓存位于数据盘 `.../platform/serving-cache/<uid>/`；TMPDIR 使用短路径 `.../platform/tmp/m<task>r<run>`，避免 Unix socket 路径超过 107 字节。服务账户创建的缓存根目录对推理账户授予写权限；不递归改动推理进程已创建文件的 ACL。

`TRAINING_SERVING_USER=yunhao` 对应当前推理服务账户。导出只向该账户授予父目录遍历、serving 权重和 register 文件读取权限。服务账户 `llm` 继续拥有训练与导出目录。

现有推理适配器使用了与训练略有不同的提示词格式。`patch_serving_template.py` 在新模型部署时检查并应用一处幂等补丁，仅影响 `tinyllava-qwen2-task-` 前缀，使其与 `qwen2_base` 格式一致；原文件备份在 `.../platform/compatibility-backups/`。旧模型 UID 行为保持原有逻辑。更新 Xinference 依赖后应重新验证此补丁；若基线不匹配，部署会明确失败。

平台图文接口继续使用 `POST /api/models/{id}/chat`、`model:inference` 权限和数据范围检查。请求新增可选 `image_data_url`：仅 PNG/JPEG/WebP 的 inline base64，最多 5 MiB、2000 万像素、单帧，并完整解码校验。拒绝外部 URL、文件路径和 SVG。图片不会保存到模型的最近推理记录中；最近记录只保留问题和回答。

新训练模型默认使用 temperature=0。服务器后端新增 Pillow 依赖，实装版本为 12.3.0，与训练环境隔离。

## 控制接口和运维

- `POST /api/tasks/{id}/export`：导出或重试，复用 task:create。
- `GET /api/tasks/{id}/exports`、`GET /api/tasks/{id}/exports/{export_id}/logs?offset=0`：历史和日志，task:view。
- `POST /api/tasks/{id}/exports/{export_id}/stop`：取消排队或运行中的导出，task:stop。

导出复用独立 worker 和 GPU 锁。worker 被强制终止时，systemd 清理子进程，重启后将中断导出标记失败；训练状态仍保持 completed。之后可以只重试导出。

部署前数据库备份：`/data/HxProject/backups/p2-20260908-110438/platform.db`。新增表通过现有 init_db 建立。现有后端和 worker 服务名不变。

## 验收记录

详见 `training/tinyllava/p2-report.json`。验收包含：自动训练到模型注册、重复提交幂等、导出崩溃后单独重试、GPU 1 实际部署、红/蓝图片 API 推理、拒绝远程图片 URL、前后端检查及权限收集。

已部署的验收模型为模型 #3（任务 #9、运行 #6），UID `tinyllava-qwen2-task-9-run-6`，位于 GPU 1。自动流程任务 #10 注册模型 #5，保留为未部署版本。后续 P3 再实现验证集、早停、断点续训、双卡和 3B；P4 覆盖 QLoRA、全量训练和多节点。
