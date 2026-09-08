# TinyLLaVA Factory 真实训练接入计划

日期：2026-09-08。状态：P0–P4（单机）已在 Ubuntu 验收通过；多节点留待后续。当前运行说明见 `docs/tinyllava-p3-p4-operations.md`；历史阶段见 `docs/tinyllava-p1-operations.md` / `docs/tinyllava-p2-operations.md`；阶段报告见 `training/tinyllava/p0-report.json`～`p4-report.json`。

## 1. 推荐方案与范围

在 `/data/HxProject/TinyLLaVA_Factory` 部署独立训练环境，由 LLM 管理平台的独立 worker 调用训练进程。复用现有数据集、任务、算力节点、模型版本与推理模块，补齐图文数据准备、真实执行、日志指标、checkpoint、导出转换和部署验证。

第一阶段以已有 **TinyLLaVA-Qwen2-0.5B-SigLIP 的自定义 LoRA 微调** 为验收对象，成功后验证 Qwen2.5-3B。默认沿用此前单台 Ubuntu、双 RTX 4090 的环境假设，实施时必须现场核实。当前 P1 支持单机单卡；双卡在 P3 实测通过后开放。GPU 按任务独占租约管理。

基础模型的连接器预训练、视觉塔训练、全量微调、QLoRA、多机分布式作为后续能力逐项开放。平台已有 Qwen3 等推理模型不因此自动成为 TinyLLaVA 可训练模型，应按架构和实测白名单过滤。

## 2. 计划编写时的基线（P0/P1 实施前）

| 位置 | 当前行为 | 接入要求 |
|---|---|---|
| `backend/app/api/tasks.py` | 创建和重试均调用 `TrainingSimulator.start_task`，停止调用模拟器 | 改为持久化入队，worker 执行和停止真实进程 |
| `backend/app/training_script.py` | 展示通用 `python scripts/train.py` 命令 | 根据 TinyLLaVA 专用参数生成实际 argv，并由同一配置生成展示命令 |
| `backend/app/services/training_simulator.py` | 模拟 loss、checkpoint 和 adapter 文件 | 真实模式禁用，历史模拟记录保留明确来源标记 |
| `backend/app/services/compute_scheduler.py` | 主要按节点总卡数和标签分配，没有真实 GPU 互斥租约 | 实现原子占卡、排队、训练和推理共享的资源检查 |
| `backend/app/api/datasets.py` | 上传 JSON/JSONL/CSV/TXT | 增加图文数据包及图片根目录管理，转换为官方 JSON 格式 |
| `backend/app/models/task.py` | 已有配置、指标、checkpoint 步数、节点和 GPU 字段 | 增加持久化运行信息与执行批次 |
| `tasks.py` 完成回调 | 固定输出路径、固定 `size_gb=7.0`，完成即创建模型 | 以已验证的实际产物注册，计算真实大小，幂等创建 |
| `backend/app/services/real_model_env.py` | 扫描 HxProject 一级目录；Qwen 部分部署路径和 UID 固定 | 按运行 manifest 注册新版本和独立 serving 路径 |
| `frontend/src/views/Tasks.vue`、`Datasets.vue` | 已有训练表单、任务详情和数据集界面 | 保留入口，增加训练能力、数据校验、状态和产物展示 |

本地 `E:/HxProject` 已看到两份原始 TinyLLaVA-Qwen 权重配置，以及 `Tinyllava_vllm/scripts/convert_tinyllava_qwen_to_vllm_llava.py`。该转换脚本以固定模型选项为入口，不能直接假定支持任意新任务输出。Ubuntu 对应文件和版本尚未现场核实。

## 3. 数据与控制流

```mermaid
flowchart TD
  UI[现有训练任务页面] --> API[FastAPI 校验权限与配置]
  API --> DB[(任务与运行批次)]
  DB --> W[独立 training worker]
  W --> G[GPU 租约与环境预检]
  G --> D[冻结数据集与配置快照]
  D --> T[TinyLLaVA 训练进程]
  T --> E[结构化指标 日志 Checkpoint]
  E --> DB
  T --> A[原始训练产物校验]
  A --> M[LoRA 合并与完整模型导出]
  M --> C[vLLM 格式转换与图文验证]
  C --> R[注册微调模型独立版本]
  R --> X[现有 Xinference 部署入口]
```

API 只创建任务和提交控制请求。长时训练不放在 HTTP 请求、FastAPI BackgroundTasks 或 API 进程内的 asyncio 任务中。第一版 worker 部署在同一台 Ubuntu，使用现有数据库持久化队列和租约，避免引入暂时不需要的队列基础设施。

若平台实际运行在 Windows、训练在 Ubuntu，则必须增加经过认证的远程执行/回传通道；不能把数据库中的远程节点选择当成远程执行已经实现。该情况需要调整本方案的 worker 接入方式和数据同步路径。

## 4. Ubuntu 部署

### 4.1 目录约定

以下为拟新增路径，原始模型目录需现场核实：

```text
/data/HxProject/
├── Tinyllava_vllm/                    # 现有推理项目及独立环境
├── TinyLLaVA_Factory/                 # 官方训练源码，锁定 commit
├── TinyLLaVA-Qwen2-0.5B-SigLIP/        # 原始训练源，禁止就地覆盖
├── TinyLLaVA-Qwen2.5-3B-SigLIP/
├── envs/tinyllava_factory/            # 独立训练环境
├── cache/huggingface/                 # 训练依赖的模型与 processor 缓存
└── training/
    ├── datasets/<dataset_id>/<version>/
    │   ├── train.json
    │   ├── val.json                   # 可选
    │   └── images/
    └── runs/<task_id>/<attempt_id>/
        ├── manifest.json
        ├── config.json
        ├── stdout.log
        ├── events.jsonl
        ├── output/                   # 原始产物与 checkpoint
        ├── merged/                   # 完整 TinyLLaVA 导出
        └── serving/                  # vLLM 兼容版本
```

运行账户使用非 root 服务账户，为任务目录配置读写权限，为模型源配置读取权限。需要预留原始权重、checkpoint、合并模型和 serving 多份拷贝所需空间；按实际模型文件大小和保留策略计算，不采用固定“剩余若干 GB 即足够”的判断。

### 4.2 安装步骤

1. 记录 Ubuntu、驱动、GPU、显存、内存、磁盘、CUDA toolkit 和 gcc 版本。检查 `nvidia-smi`、`nvcc --version`；前者显示的 CUDA 支持版本不等于已安装 toolkit。核实两张卡的推理占用和维护窗口。
2. 获取官方代码并选定通过验收的 commit。不要把定期拉取 main 作为生产升级流程。
3. 按官方建议创建 Python 3.10 独立 Conda 环境并执行 editable install。当前官方依赖固定了 torch 2.0.1、transformers 4.40.1、DeepSpeed 0.14.0 等；它要求 Pydantic 1，而平台要求 Pydantic 2，必须隔离。[官方安装说明](https://github.com/TinyLLaVA/TinyLLaVA_Factory/blob/main/README.md)、[依赖声明](https://github.com/TinyLLaVA/TinyLLaVA_Factory/blob/main/pyproject.toml)
4. 验证 PyTorch CUDA 构建、驱动和 toolkit 的组合后安装 FlashAttention。官方 README 给出的版本是 2.5.7；编译失败应记录原因并固定兼容组合，不直接全量升级环境。
5. 保存 Factory commit、补丁版本、`pip freeze`、CUDA/驱动信息到部署记录及任务 manifest。

安装命令骨架如下，`VERIFIED_COMMIT` 必须由部署人员替换为实际验收版本；此处尚未执行：

```bash
cd /data/HxProject
git clone https://github.com/TinyLLaVA/TinyLLaVA_Factory.git
cd TinyLLaVA_Factory
git checkout VERIFIED_COMMIT
conda create -p /data/HxProject/envs/tinyllava_factory python=3.10 -y
conda activate /data/HxProject/envs/tinyllava_factory
python -m pip install --upgrade pip
python -m pip install -e .
python -m pip install flash-attn==2.5.7 --no-build-isolation
python -m pip check
```

该命令并非已验证安装配方。需先通过 CUDA/torch/FlashAttention 编译和模型加载测试，必要的依赖修正纳入版本记录。

### 4.3 模型加载和小样本验证

先选原始 `TinyLLaVA-Qwen2-0.5B-SigLIP`，不能选 `Tinyllava_vllm/vllm_models/...`。检查 Factory 类注册、模型 config、权重完整性、tokenizer、SigLIP image processor 是否能离线加载。本地配置引用 `google/siglip-so400m-patch14-384`，仅有主模型权重未必包含全部 processor 缓存。

用 20–50 条真实图文样本跑 10–20 个优化步骤，验证前向、反向、LoRA 可训练参数、保存、重新加载及图文生成。推荐起始试验值：单卡、每卡 batch=1、梯度累积=8、LoRA r=8 或 16、冻结视觉塔、训练连接器、开启梯度检查点；序列长度从 1024 开始，检查图像 token 和监督答案没有被截断。精度依据环境测试选择 fp16 或 bf16，二者互斥。

这些是启动验证用配置，不是最佳效果或显存承诺。先验证单卡，再验证双卡；双卡全局 batch 按 `GPU 数 × 每卡 batch × 梯度累积` 计算。每卡显存仍需分别满足，不能按一块连续 48GB 显存估算。

### 4.4 服务化

拟新增 `deploy/llm-training-worker.service`。worker 运行在平台后端环境，通过训练环境的绝对 Python/DeepSpeed 路径启动子进程。使用 systemd 管理 worker，设置工作目录、账户、环境文件、重启策略及日志轮转。

每次执行保存 PID、进程组、启动时间、节点、运行批次和心跳；终止训练覆盖整个 DeepSpeed 进程组。worker 异常后重新核实进程身份和 GPU 状态，再标记失败或恢复监控，禁止仅凭 PID 杀进程或重复启动任务。第一版可采用 worker 退出时清理其训练子进程的明确策略，重启后将中断批次标为失败；checkpoint 恢复由独立操作触发。

拟新增平台配置：

```dotenv
TRAINING_BACKEND=tinyllava
TINYLLAVA_FACTORY_ROOT=/data/HxProject/TinyLLaVA_Factory
TINYLLAVA_TRAIN_PYTHON=/data/HxProject/envs/tinyllava_factory/bin/python
TRAINING_DATA_ROOT=/data/HxProject/training/datasets
TRAINING_RUNS_ROOT=/data/HxProject/training/runs
TRAINING_MAX_CONCURRENT_JOBS=1
```

保留现有 `HXPROJECT_*` 推理配置。任务进程使用自己的 `HF_HOME` 和 GPU 选择，不修改推理环境。

## 5. 代码实施拆分

### 5.1 训练执行与状态

拟新增 `backend/app/services/training_worker.py`、`tinyllava_runner.py`，复用现有任务 API。

- 创建任务：检查训练源、数据、参数、权限，保存配置快照并入队；资源不足保持排队，不启动模拟器。
- worker：原子领取任务和 GPU 租约，生成 argv，设置工作目录与环境，以 `shell=False` 执行；不执行前端提交的任意脚本字符串。
- 运行批次：新增 `TrainingRun` 表保存 attempt、节点/GPU、进程身份、工作目录、心跳、退出码、失败阶段与 checkpoint。任务重试新建批次，不覆盖旧日志和权重。
- 状态：`pending → preparing → running → finalizing → completed`；另有 `stopping/cancelled/failed`。训练完成与 serving 导出状态分别保存，导出失败可以单独重试，不能伪装训练失败后从头重训。
- 停止：同时支持取消排队任务；运行任务发送进程组终止信号，超时强制清理，确认子进程退出后释放 GPU。
- 注册产物：只有退出状态和产物校验均符合预期才创建模型记录；按 task/run 唯一约束保证幂等。
- 数据库升级：补充项目现有建库/升级机制，对旧任务标记 legacy 或 simulated，避免把历史占位权重当作可部署模型。上线前备份数据库并验证升级和回滚。

### 5.2 专用参数与训练入口

拟在平台仓库新增受版本管理的训练入口 `training/tinyllava/train_entry.py`，部署后由 Factory 环境加载执行，复用其模型、recipe、dataset 和 trainer。这样可以维护日志 callback、验证集和恢复能力，而不用每个任务改写官方 shell 文件。

| 平台字段 | TinyLLaVA 映射/处理 |
|---|---|
| 模型训练源 | `pretrained_model_path`，指向原始 TinyLLaVA 权重 |
| 数据集和图片根目录 | `data_path`、`image_folder` |
| `max_seq_length` | 映射 `model_max_length`，并显式校验 tokenizer 的实际长度 |
| `use_lora=true` | `training_recipe=lora`、`tune_type_llm=lora` |
| 视觉塔/连接器 | 首版 `frozen` / `full` |
| `eval_strategy` | 上游参数名 `evaluation_strategy`；仅在有真实验证集支持时开放 |
| LoRA、batch、lr、epoch 等 | 白名单、类型、范围及组合校验后传参 |
| 模板 | 从已验证的 Qwen2/Qwen2.5 配方确定 `conv_version`，不能套用 Phi 示例 |
| GPU | 以租约得到的具体设备构造 DeepSpeed include 参数，并记录物理索引/UUID 映射 |
| checkpoint | 对新增入口显式实现 `trainer.train(resume_from_checkpoint=...)` |

官方入口读取 tokenizer 的长度自模型 config，最后直接调用 `trainer.train()`；因此不能认为添加命令行参数就已经实现有效长度控制和恢复。官方 dataset 工厂返回 `eval_dataset=None`，平台现有验证集、自动切分和早停需要补实现，或在首版明确禁用。[训练入口](https://github.com/TinyLLaVA/TinyLLaVA_Factory/blob/main/tinyllava/train/custom_finetune.py)、[数据加载实现](https://github.com/TinyLLaVA/TinyLLaVA_Factory/blob/main/tinyllava/data/dataset.py)

QLoRA 后续单独验证 recipe、量化加载和保存/合并路径，不能仅把现有 `quantization_bits=4` 透传当作完成接入。[参数定义](https://github.com/TinyLLaVA/TinyLLaVA_Factory/blob/main/tinyllava/utils/arguments.py)、[QLoRA recipe](https://github.com/TinyLLaVA/TinyLLaVA_Factory/blob/main/tinyllava/training_recipe/qlora_recipe.py)

### 5.3 数据集

扩展 Dataset 的格式、图片根目录、版本/hash 和校验结果。提供图文 ZIP 上传或受控服务器目录导入，禁止任意服务器路径访问。解压时校验路径穿越、链接逃逸、文件数量和总大小；逐条检查图片存在且可解码、对话角色与顺序、重复 ID、图像占位符和有效监督 token。

官方格式为 JSON 数组，每条包含 `id`、`image` 和 `conversations`；JSONL 需先转换。`image` 按相对图片根目录解析，首版支持单图对话。[自定义微调说明](https://github.com/TinyLLaVA/TinyLLaVA_Factory/blob/main/CUSTOM_FINETUNE.md)

```json
[
  {
    "id": "sample-001",
    "image": "images/001.jpg",
    "conversations": [
      {"from": "human", "value": "<image>\n请描述这张图片。"},
      {"from": "gpt", "value": "图片中有一辆停在路边的汽车。"}
    ]
  }
]
```

该示例的 `image_folder` 应指向包含 `images/` 的数据集版本目录。训练输入冻结为快照；验证集固定 seed 切分，并按图片/业务实体分组去重，避免同一图片进入训练和验证两侧。

### 5.4 指标与 checkpoint

在 Trainer callback 中仅由 rank 0 写入结构化 JSONL 事件：run ID、事件序号、global step、总步数、epoch、loss、learning rate、eval loss、checkpoint 路径和时间。worker 按偏移增量入库，前端复用已有图表，不能继续生成模拟指标。

日志落盘并轮转，接口按游标分页或增量返回；不要每步重写整个长日志字段。进度以实际优化 step 计算；没有验证集时显示“未评估”，不伪造 eval loss。首版可继续轮询接口，避免为实时展示额外引入不必要的服务。

区分三种操作：失败重试（新 attempt）、从完整 checkpoint 恢复（保留优化器/调度器/RNG 等状态）、基于已有微调模型继续训练（新任务和新版本）。只有真实存在且完整可恢复的 checkpoint 才显示恢复操作。新增恢复功能时一并配置权限。

### 5.5 GPU 调度

在 `compute_scheduler.py` 增加节点真实可用性、运行环境能力、GPU 租约和显存预检，真实训练排除 Mock 节点。训练与现有模型部署入口共用同一占用检查，防止推理模型启动后占用训练卡。

第一版每张 GPU 独占；实际 `nvidia-smi` 已被其他进程占用的卡也不能仅凭平台租约为空就分配。指定卡不可用时排队或返回明确原因，不静默换卡。双卡任务原子获取两张卡；worker 重启和进程退出时完成租约核对与释放。

### 5.6 训练产物到推理

新增 `training_artifacts.py` 管理产物 manifest 和校验。原始产物、完整合并模型、serving 模型分别记录路径与格式。

官方 LoRA 保存流程包含 adapter、语言模型、视觉塔和连接器相关文件，不能只搬运 `adapter_model.safetensors`。需按固定 recipe 还原全部模块，合并 LoRA，导出完整 TinyLLaVA checkpoint，并在训练环境重载测试。[LoRA 保存实现](https://github.com/TinyLLaVA/TinyLLaVA_Factory/blob/main/tinyllava/training_recipe/lora_recipe.py)

随后复用本地 Qwen→vLLM 转换逻辑，将固定模型选项改为经过校验的任意 `source_dir`、`output_dir`。验证权重映射、tokenizer、processor、图像 token、连接器和 config；对同一图文样本比较转换前后的生成或 logits（允许合理数值误差）。训练和转换分别使用各自锁定环境。

每个版本生成唯一 `model_uid`、register 文件和准确的 serving 路径。修改 `real_model_env.py` 的固定名称路径推断，避免新任务重新指向旧的 0.5B/3B 模型。模型记录保存实际大小、源任务、数据版本、训练参数、Factory commit、合并与转换版本及导出状态。

注册模型不自动占卡部署；通过现有部署按钮和资源检查启动。当前平台 `chat_completion` 构造纯文本消息，需要增加图片输入和 OpenAI 多模态消息封装，才能在平台内验收训练后的图文效果；沿用 `model:inference` 权限并对图片访问做约束。

### 5.7 前端、API 与权限

优先复用 `task:create`、`task:view`、`task:stop`、现有 dataset 权限、`model:deploy` 和 `model:inference`，具体名称以现有权限表核对为准。若新增 `task:resume` 等操作，必须同步按钮权限、路由 meta、后端 `require_permission`、`permissions.json`、`ACTION_NAMES`、角色授权，再运行 `frontend` 的 `npm run collect-permissions`。

补充的 API 建议：训练能力/参数查询复用现有接口；新增任务预检、增量日志、恢复 checkpoint 和重试导出接口。所有接口继续检查用户数据范围及关联数据集/源模型访问权。

界面应明确区分“可训练”“训练完成”“导出中”“可部署”“导出失败”，展示真实 GPU、运行批次、数据校验结果和失败阶段。不支持的 QLoRA、早停等配置禁用并说明条件，不能接受后静默忽略。

## 6. 实施阶段与验收

| 阶段 | 交付内容 | 验收条件 |
|---|---|---|
| P0：兼容性验证 | 服务器环境记录、固定版本、模型加载、样本训练及导出转换验证 | 0.5B 真实反向更新；保存后重载；转换后图文推理成功；确认现有转换能扩展到新产物 |
| P1：真实任务闭环 | worker、数据准备、参数映射、租约、真实日志、停止、运行批次 | 页面提交能实际训练；错误配置不启动；任务停止后 GPU 释放；后端重启不会重复训练 |
| P2：模型管理与部署 | 产物合并导出、独立版本注册、多模态推理测试 | 新 UID 加载新任务权重；旧模型不被覆盖；导出失败可重试；来源和参数可追溯 |
| P3：训练管理完善 | 验证集、早停、断点续训、双卡、3B 模型 | eval loss 来自真实验证集；恢复保持 step/优化器状态；双卡只占所选卡；3B 实测通过 |
| P4：扩展 | QLoRA、全量/连接器预训练、多节点执行 | 每种配置独立通过训练—保存—加载—推理验收，再开放 UI |

P0 必须先于大规模平台改造，尤其要验证 Qwen 模型加载与 LoRA recipe 的匹配，不能仅以官方 Phi 示例存在推定本地 Qwen 权重可直接工作。当前读取的 LoRA 实现直接访问 `model.peft_config`，需要在加载试验中覆盖该属性兼容性并把必要修正固定为补丁。

需要的自动化验证集中在参数/数据校验、状态转移与幂等、租约竞争、非零退出/取消、checkpoint 不完整、产物注册及权限；GPU 验收覆盖真实单卡训练、停止释放、恢复和训练后图文推理。不用模拟 loss 曲线替代 GPU 集成验收。

## 7. 实施前现场确认项

- Ubuntu 上平台实际安装路径、运行账户，以及平台后端是否与 GPU 在同机。
- 当前 GPU 型号、显存、驱动/toolkit、推理常驻进程和可分配训练卡。
- 两份原始 TinyLLaVA 权重、processor 缓存和现有转换脚本是否与本地副本一致。
- 第一份业务图文数据的结构、图片数量、典型对话长度及验证集划分方式。

这些信息影响部署命令和训练预设，不阻碍按本计划继续准备适配代码。首个实施里程碑建议为 P0：0.5B 小样本真实微调及转换推理验证。

## 8. 来源与验证边界

用户提供的中文站点本次未能通过浏览工具读取，已以 TinyLLaVA 官方 GitHub 的 README、依赖声明、custom finetune、dataset、arguments 和 recipe 源码核对。网页读取于 2026-09-08，正式部署仍需锁定具体 commit。

本计划结合当前 `E:/llm-manager` 和 `E:/HxProject` 的只读检查形成。以上是编写计划时的验证边界；后续实测结果以 `training/tinyllava/p0-report.json` 和阶段实施记录为准。
