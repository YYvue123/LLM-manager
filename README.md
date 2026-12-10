# LLM 微调平台

面向企业内部模型研发与应用交付的大模型管理平台，统一管理数据集、基础模型、微调训练、模型评估、推理服务与算力资源，形成从数据准备到业务调用的完整工作流程。

平台采用前后端分离架构，以 Vue 3 构建管理控制台，FastAPI 提供业务接口，独立训练 Worker 执行 TinyLLaVA 训练，通过 Xinference / vLLM 提供模型服务，并以 OpenAI 兼容接口对接业务应用。

## 目录

- [核心能力](#核心能力)
- [系统架构](#系统架构)
- [业务流程](#业务流程)
- [技术栈](#技术栈)
- [部署与运行](#部署与运行)
- [数据集规范](#数据集规范)
- [推理 API](#推理-api)
- [权限与数据访问](#权限与数据访问)
- [配置说明](#配置说明)
- [项目结构](#项目结构)
- [开发与运维](#开发与运维)
- [参考文档](#参考文档)

## 核心能力

### 研发工作台

集中展示数据集、训练任务与模型资产概况，提供任务待办、训练趋势、设备占用矩阵与模型对比信息。统计和列表遵循当前用户的数据访问范围，便于跟踪研发进度与资源使用情况。

### 数据集与模型资产

- **数据集管理**：支持文本文件和图文 ZIP 上传、样本预览、格式校验、下载与版本管理；通过版本谱系关联上下游数据及训练任务。
- **基础模型管理**：维护模型信息与训练来源，为微调任务提供统一的模型选择入口。
- **微调模型管理**：关联来源任务、训练参数和模型文件，支持模型谱系查看、文件下载、继续微调、部署及在线推理测试。
- **提示词管理**：集中维护 System 提示词模板，支持分类、预览、启停与模型绑定，在推理时应用模型对应的系统提示词。
- **业务标签管理**：通过能力分类和业务场景描述模型用途，为模型筛选和推理调度提供依据。

### 训练与实验管理

基于 TinyLLaVA 训练链路，支持从基础模型或已有微调模型创建任务，配置训练集、验证集、节点、设备及训练参数。

- 支持 LoRA、8-bit QLoRA、语言模型全量训练和连接器训练配置。
- 支持验证集、早停、Checkpoint 保存、断点续训及单机多卡训练。
- 提供训练参数预设、显存与耗时预估、进度、Loss 曲线、日志和 Checkpoint 下载。
- 支持任务停止、失败重试、实验分组、任务模板与实验结果对比。
- 训练完成后执行权重导出与服务格式转换，注册独立 serving UID，衔接模型部署流程。

### 自动评估与人工评估

| 评估方式 | 能力 |
| --- | --- |
| 自动评估 | 对已部署模型调用真实推理，按评估集生成逐条结果，计算 BLEU、ROUGE、Accuracy、Exact Match、长度比例等规则指标，提供任务进度与评估报告 |
| 人工评估 | 在同一样本下对照参考答案、基线模型和待评估模型输出，支持评分、问题标注、评审记录与样本筛选 |
| 基线对比 | 基线可使用另一条已部署平台模型，或通过 OpenAI 兼容配置接入远程模型 |
| 结果分析 | 汇总对比结果、类别分布与 Bad Cases，支持报告 JSON 导出 |

自动评估指标采用平台内置的规则实现，适合在相同数据与配置下进行实验对比；人工评审用于补充业务质量判断。

### 模型服务与统一调度

- 通过 Xinference 管理模型服务，并使用 vLLM 执行相应模型推理。
- 支持指定节点与设备部署、停止服务、查看部署信息及复制调用示例。
- 提供 OpenAI 兼容的模型列表和 Chat Completions 接口，支持文本、图文请求及 SSE 响应。
- 支持指定 serving UID 调用，或通过 `model=auto` 按能力、场景与关键词规则选择候选模型。
- 提供最小负载、轮询、优先级调度策略，以及共享并发配额、超时、重试、熔断和调用日志。

### 算力与系统管理

- 管理 NVIDIA / 昇腾算力节点的厂商、设备数量、标签与状态。
- 按设备展示训练任务与已部署模型的资源占用，训练与部署共享设备租约管理。
- 使用 `nvidia-smi` / `npu-smi` 采集本机设备状态，提供 CPU、内存、磁盘、网络及加速设备监控。
- 提供用户、角色、权限、个人中心、个人推理 Key、消息通知、操作审计和在线接口文档。

## 系统架构

```mermaid
flowchart TB
    Console["Vue 3 管理控制台"]
    Client["业务应用 / API 客户端"]
    Nginx["Nginx · 静态资源与反向代理"]
    API["FastAPI · 认证、RBAC 与业务接口"]
    Router["推理路由 · 候选选择、并发与故障控制"]
    DB[("SQLite · 业务数据与运行状态")]
    Files[("文件存储 · 数据集、日志与模型产物")]
    Worker["独立训练 Worker"]
    Train["TinyLLaVA Factory · 训练与权重导出"]
    Serving["Xinference / vLLM · 模型服务"]
    Device["设备采集与租约 · NVIDIA / 昇腾"]

    Console --> Nginx
    Client --> Nginx
    Nginx -->|/api/| API
    Nginx -->|/inference/v1/| API
    API --> DB
    API --> Files
    API --> Router
    Router --> Serving
    Worker <--> DB
    Worker --> Train
    Train --> Files
    Files --> Serving
    API --> Device
    Worker --> Device
```

平台由管理服务、训练执行和模型服务三个运行单元组成：

| 运行单元 | 职责 |
| --- | --- |
| 管理服务 | 承载 Web 控制台、业务 API、认证授权、资源管理、评估和推理入口 |
| 训练执行 | 独立 Worker 消费训练队列，在专用 Python 环境中运行训练、保存产物并回写状态 |
| 模型服务 | 加载导出权重，提供推理能力，由平台统一管理部署信息和调用入口 |

业务元数据与运行状态存储于 SQLite；数据文件、训练快照、Checkpoint 和导出权重存储于文件系统。训练进程与 Web 服务分离，训练环境与后端依赖独立配置。生产环境使用 systemd 管理后端和训练 Worker，Nginx 提供统一访问入口。

## 业务流程

1. **准备资源**：配置算力节点、训练环境与模型服务，维护基础模型和业务标签。
2. **准备数据**：上传数据集，检查样本内容、格式及版本关系，选择训练集与验证集。
3. **创建训练**：选择模型来源、训练配方、参数和设备，可归入实验分组或复用任务模板。
4. **跟踪实验**：查看任务进度、日志、Loss 和 Checkpoint，对比实验结果。
5. **交付模型**：训练完成后生成模型记录及服务权重，选择设备部署并进行推理测试。
6. **评估质量**：运行自动评估，或与基线模型进行逐样本人工对比，分析错误案例。
7. **接入业务**：使用个人推理 Key 调用指定模型，或通过统一调度入口访问匹配的模型服务。

## 技术栈

| 层级 | 技术 |
| --- | --- |
| 前端 | Vue 3、Vite、Vue Router、Pinia、Element Plus、ECharts、Axios |
| 后端 | Python、FastAPI、Pydantic、SQLAlchemy 异步 ORM、aiosqlite、HTTPX |
| 数据与认证 | SQLite、JWT、bcrypt、RBAC |
| 模型训练 | TinyLLaVA Factory、独立训练 Worker、LoRA / QLoRA |
| 模型服务 | Xinference、vLLM、OpenAI 兼容 HTTP API、SSE |
| 部署运维 | Ubuntu、Nginx、systemd、Gunicorn / Uvicorn |
| 端到端测试 | Playwright |

## 部署与运行

### 环境准备

- **生产系统**：Ubuntu 22.04 / 24.04，具备 sudo 权限。
- **基础运行时**：Python 3.10 及以上；生产部署脚本安装 Node.js 22，或保留已安装的更高版本。
- **训练与推理**：按设备准备驱动、计算运行时、模型权重、TinyLLaVA Factory 环境及 Xinference / vLLM 服务。
- **存储**：为上传数据、训练快照、Checkpoint、导出权重与运行缓存规划持久化目录。

部署脚本负责应用依赖、前端构建、systemd 和 Nginx 配置；设备驱动、训练环境、模型权重及推理运行时需按服务器环境单独准备。

### Ubuntu 部署

在仓库根目录执行：

```bash
sudo bash deploy/deploy.sh
```

默认安装至 `/opt/llm-manager`，运行账户为 `llm`。部署后通过 `http://<服务器地址>/` 访问平台。

首次初始化的管理员账号为 `admin`，初始密码为 `admin123`。登录后修改密码，并按实际环境检查 `/opt/llm-manager/backend/.env` 中的密钥、目录、训练和推理配置。

更新已安装实例：

```bash
sudo bash /opt/llm-manager/deploy/update.sh --skip-apt
```

部署脚本保留已有 `.env` 和生产数据库。安装选项、更新备份与恢复操作见 [Ubuntu 部署指南](docs/deployment-ubuntu.md)。

### 本地开发

在仓库根目录创建后端环境：

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Windows PowerShell 使用 `.\.venv\Scripts\Activate.ps1` 激活环境，使用 `Copy-Item .env.example .env` 复制配置。

根据本机环境编辑 `.env`，然后启动后端：

```bash
python init_db.py
python run.py
```

在另一终端从仓库根目录启动前端：

```bash
cd frontend
npm install
npm run dev
```

训练 Worker 在后端目录、激活后端虚拟环境后单独启动：

```bash
python -m app.services.training_worker
```

| 入口 | 地址 |
| --- | --- |
| 管理控制台 | `http://localhost:5173` |
| 后端 API | `http://localhost:8000/api` |
| Swagger UI | `http://localhost:8000/docs` |
| OpenAPI Schema | `http://localhost:8000/api/openapi.json` |

Vite 将 `/api` 和 `/inference` 等请求代理至本地后端。真实训练使用 `TRAINING_BACKEND=tinyllava`，并配置独立训练解释器；仅演示管理流程时可使用 `simulated`。无加速设备的本地演示可设置 `GPU_ALLOW_MOCK=true`，生产环境保持 `false`。

## 数据集规范

| 数据类型 | 文件格式 | 结构要求 |
| --- | --- | --- |
| 纯文本监督数据 | `.json`、`.jsonl`、`.csv`、`.txt` | 支持 `conversations`，或 `prompt` 与 `response` / `output` / `answer`，或 `instruction` 与 `output` 等结构 |
| 图文训练数据 | `.zip` | 根目录包含 `train.json` 和 `images/`，对话中 `human` / `gpt` 成对，带图样本首轮包含一个 `<image>` 标记 |

图文数据包示例：

```text
dataset.zip
├── train.json
└── images/
    ├── sample-001.jpg
    └── sample-002.jpg
```

```json
[
  {
    "image": "images/sample-001.jpg",
    "conversations": [
      {"from": "human", "value": "<image>\n请描述图片中的内容。"},
      {"from": "gpt", "value": "图片中是一份设备巡检记录。"}
    ]
  }
]
```

同名数据集再次上传时，平台在当前用户可见版本中建立父子关系并递增版本号。训练入队前再次校验格式；数据版本、训练任务和模型来源共同构成可追溯的实验链路。

## 推理 API

对外推理入口为 `/inference/v1`，使用**个人中心生成的个人推理 Key**认证。管理 API 使用登录 JWT，两类凭证分别用于各自的接口。

以下示例在 Bash 中执行：

```bash
export LLM_BASE_URL="http://<服务器地址>/inference/v1"
export LLM_API_KEY="<个人推理 Key>"

# 查询已部署模型的 serving UID
curl "$LLM_BASE_URL/models" \
  -H "Authorization: Bearer $LLM_API_KEY"

# 调用指定模型，将 <serving_uid> 替换为查询结果中的 id
curl "$LLM_BASE_URL/chat/completions" \
  -H "Authorization: Bearer $LLM_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"<serving_uid>","messages":[{"role":"user","content":"你好，请介绍你的能力。"}]}'
```

自动调度与 SSE 示例：

```bash
curl -N "$LLM_BASE_URL/chat/completions" \
  -H "Authorization: Bearer $LLM_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "auto",
    "strategy": "least_busy",
    "messages": [{"role": "user", "content": "请总结这段巡检记录。"}],
    "stream": true
  }'
```

`model=auto` 时还可通过 `capabilities`、`scenarios` 和 `use_rules` 筛选候选池；模型绑定的有效 System 提示词会在推理时应用。不同后端适配器的流式输出节奏由其实现决定。

业务应用应使用平台统一入口。生产内网地址指向 Nginx 对外服务地址；模型页面可复制内网或外网调用示例。公共推理、页面测试与评估共享每模型并发配额，配额占满返回 HTTP `429`。

调度参数与运行机制见 [模型调度说明](docs/model-scheduling.md)；管理接口以平台内「接口文档」及实时 OpenAPI Schema 为准。

## 权限与数据访问

平台使用 RBAC 对页面、按钮及后端接口实施权限控制，权限码格式为 `resource:action`，例如 `task:create`、`model:deploy`、`model:evaluate`。

| 默认角色 | 访问定位 |
| --- | --- |
| 管理员 | 系统配置、用户与角色管理，以及全部业务管理权限 |
| 研究员 | 数据、训练、模型、评估和算力等研发业务操作，默认按本人数据范围访问 |
| 访客 | 业务信息查看，以及按角色配置开放的推理测试、模型下载和评估查看 |

角色权限与数据范围共同决定访问结果。`own` 数据范围下，任务、模型、工作台统计和数据集谱系按用户可见性过滤，平台内置数据集按对应规则共享。人工评审提交由独立权限控制。

新增受控页面、按钮或 API 时，应同步权限声明、后端校验、权限清单与角色配置，具体规则见 [AGENTS.md](AGENTS.md)。

## 配置说明

后端配置文件为 `backend/.env`，模板见 [backend/.env.example](backend/.env.example)。

| 配置项 | 用途 |
| --- | --- |
| `SECRET_KEY` | JWT 签名密钥，生产环境使用随机长字符串 |
| `DATABASE_URL` | 数据库连接，默认使用 SQLite |
| `UPLOAD_DIR` / `MODELS_DIR` | 上传文件与模型存储目录 |
| `LOG_DIR` / `LOG_LEVEL` | 日志目录与日志级别 |
| `TRAINING_BACKEND` | 训练执行方式：`tinyllava` 或 `simulated` |
| `TINYLLAVA_TRAIN_PYTHON` | TinyLLaVA 专用训练环境解释器 |
| `TINYLLAVA_MODEL_PROFILES` | 模型别名与架构处理配置文件 |
| `TRAINING_RUNS_ROOT` / `TRAINING_DATA_ROOT` | 训练运行产物与数据快照目录 |
| `TRAINING_NODE_HOST` | 训练节点标识，需与算力节点记录的 `host` 一致 |
| `TRAINING_SERVING_USER` | 读取服务权重与缓存的 Linux 账户 |
| `HXPROJECT_XINFERENCE_ENDPOINT` | 后端访问 Xinference 的地址 |
| `HXPROJECT_INFERENCE_PROXY_ENDPOINT` | 页面展示及调用示例使用的平台代理内网地址 |
| `NVIDIA_SMI_PATH` / `NPU_SMI_PATH` | 设备状态采集工具路径 |
| `ASCEND_TRAIN_PYTHON` / `ASCEND_SERVING_PYTHON` | 昇腾训练与服务环境解释器 |
| `ASCEND_XINFERENCE_WORKER` / `NVIDIA_XINFERENCE_WORKER` | 共享 Xinference supervisor 时对应的 Worker 地址 |
| `ROUTING_MAX_INFLIGHT_PER_MODEL` | 每模型共享并发上限 |
| `ROUTING_REQUEST_TIMEOUT_SECONDS` / `ROUTING_ATTEMPT_TIMEOUT_SECONDS` | 请求总超时与单次尝试超时 |
| `ROUTING_MAX_ATTEMPTS` / `ROUTING_FAILURE_THRESHOLD` / `ROUTING_CIRCUIT_SECONDS` | 重试与熔断策略 |
| `GPU_ALLOW_MOCK` | 本地设备演示开关，生产环境为 `false` |

## 项目结构

```text
llm-manager/
├── backend/
│   ├── app/
│   │   ├── api/                认证、数据、训练、评估、调度等接口
│   │   ├── models/             数据模型
│   │   ├── services/           训练执行、推理路由、设备与权限服务
│   │   ├── middleware/         请求日志等中间件
│   │   ├── permissions.json    权限定义
│   │   └── main.py             FastAPI 应用入口
│   ├── tests/                  后端测试
│   ├── .env.example            配置模板
│   ├── init_db.py              数据库初始化
│   └── run.py                  开发服务入口
├── frontend/
│   ├── src/                    页面、组件、路由与状态管理
│   ├── scripts/                权限收集与测试脚本
│   └── specs/                  端到端测试计划与报告
├── training/tinyllava/         训练入口、模型配置、导出及校验工具
├── deploy/                    部署脚本、systemd 与 Nginx 配置
├── docs/                      部署、调度、评估与训练操作文档
└── AGENTS.md                  项目开发约定
```

## 开发与运维

前端常用命令，在 `frontend/` 目录执行：

```bash
npm run dev                  # 本地开发
npm run build                # 生产构建
npm run collect-permissions  # 收集页面与按钮权限
npm run test:e2e             # 端到端测试
```

`dev` 与 `build` 的前置脚本会自动收集权限。端到端测试场景与执行资料位于 [frontend/specs/](frontend/specs/)。

生产服务管理：

```bash
sudo systemctl status llm-backend llm-training-worker
sudo systemctl restart llm-backend llm-training-worker
sudo journalctl -u llm-backend -f
sudo journalctl -u llm-training-worker -f
```

运维时需同时关注业务数据库、上传数据、训练产物、模型权重和环境配置。运行中 SQLite 的备份采用 SQLite backup API，完整步骤见部署指南。设备监控展示整卡实际占用；vLLM 的显存预留由部署参数决定，模型权重体积与设备显存占用应分别观察。

## 参考文档

| 文档 | 内容 |
| --- | --- |
| [Ubuntu 部署指南](docs/deployment-ubuntu.md) | 安装、更新、服务配置、备份恢复与故障排查 |
| [服务端开发流程](docs/server-development-workflow.md) | 开发、同步与服务器验证流程 |
| [模型调度说明](docs/model-scheduling.md) | 统一推理入口、候选池、调度策略与运行控制 |
| [模型评估体系](docs/comparative-evaluation-overview.md) | 自动评估、人工对比、数据关联与评估 API |
| [TinyLLaVA 工具说明](training/tinyllava/README.md) | 训练环境、模型配置、导出与校验工具 |
| [训练任务操作说明](docs/tinyllava-p1-operations.md) | 数据准备、任务队列、日志、停止与重试 |
| [模型导出与推理操作](docs/tinyllava-p2-operations.md) | 权重转换、独立模型标识与平台推理 |
| [训练参数与进阶操作](docs/tinyllava-p3-p4-operations.md) | 验证集、早停、续训、多卡与训练配方 |
