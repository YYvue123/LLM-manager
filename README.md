# LLM 微调平台

企业内部 LLM 微调管理系统，包含完整前后端、RBAC 权限控制、数据集管理、训练任务与微调模型管理。

## Codex 开发助手配置

项目内置 Codex skills 和 Playwright MCP 配置模板，位于 [`.codex/`](.codex/)。

新开发者 clone 后在仓库根目录执行：

```powershell
powershell -ExecutionPolicy Bypass -File .codex\install.ps1
```

安装后重启 Codex 或新开线程，即可使用 `pw-plan`、`pw-generate`、`pw-heal`、`pw-coverage` 等 Playwright 测试工作流。

## 技术架构

| 模块 | 技术栈 |
|------|--------|
| 前端 | Vue 3 + Vite + Element Plus + Pinia + Vue Router + Axios + ECharts |
| 后端 | FastAPI |
| 认证 | JWT |
| 权限 | RBAC（角色-权限-数据范围） |
| 存储 | 本地文件系统（上传目录、模型目录） |
| 数据库 | SQLite |
| 系统监控 | psutil（跨平台）、nvidia-smi（GPU）；**无显卡时自动 Mock** |
| **算力节点** | **注册 GPU/昇腾节点、标签、状态；任务创建时自动或指定分配节点；设备状态真实/Mock 自动切换** |
| 训练 | Mock 模拟器（异步后台任务） |
| **评估** | **单模型离线评估**：Mock 执行器（BLEU·ROUGE 等）；**多模型对比评估**：同输入双路输出（baseline/微调）、数据集灌入、Mock 推理与三路 LLM 裁判轴、人工评审、报告与任务状态 |
| 追踪 | Mock MLflow（模拟） |
| 异常 | 统一异常处理（HTTPException / 422 校验 / 500 兜底） |
| 日志 | 请求日志中间件、控制台详细输出 |

## 功能说明

| 页面 | 功能 |
|------|------|
| 登录 | 表单验证、JWT 持久化、**记住我**（勾选用 localStorage 持久登录，不勾选用 sessionStorage 关浏览器即登出）、**登录后跳回未登录前访问的页面**、自动聚焦用户名、autocomplete、入场动画、401 自动跳转 |
| 仪表盘 | 统计卡片、任务趋势图、**GPU 使用率**（有 nvidia-smi 为真实数据，无则自动 Mock，并标注 Mock 角标） |
| 数据集 | 上传、分页、**条件搜索**（名称、版本、样本数、创建人、创建时间范围）、**点击查询**、样本预览、排序、下载、删除；显示创建人、创建时间 |
| 基础模型 | 点击添加时从真实 `HxProject` 的 Xinference/vLLM 配置读取候选模型；仅可添加已扫描到的真实模型；查看/编辑元数据；删除仅删除数据库记录，不会删除服务器模型文件 |
| 任务管理 | 选择基础模型或微调模型创建任务、**可选算力节点 + 具体 GPU 索引**（不选节点则调度器自动分配；选节点后可勾选 GPU0/1/…，占用/越界自动禁用）、**训练超参数配置**（含 QLoRA 4/8bit）、**显存/时间预估**、**训练脚本命令生成与查看**、**排序与筛选**（状态、GPU、**实验分组**、创建人、创建时间范围）、**点击查询**、进度条、**训练时长**、**分配节点 + 分配 GPU** 展示、详情（Loss/Eval 曲线、日志、训练参数）、停止/删除；**实验分组**可选、**保存为模板**/从模板创建；显示创建人 |
| **实验与可复现** | **实验分组**：按实验分组任务，查看同一实验下多次 run；**实验对比**：按实验或数据集筛选，对比多 run 的超参与指标；**任务模板**：保存常用配置为模板，一键创建新任务；需 task:list 权限 |
| 微调模型 | 同步真实微调产物和可部署的基础模型；版本连续、lineage 溯源、训练参数与 Metrics 展示；**真实 Xinference/vLLM 一键部署/停止与在线推理**；部署可选节点、GPU、提示词模板；列表与详情同时展示内网/外网 OpenAI 兼容 Endpoint，并可分别复制 |
| **提示词模板管理** | **System 提示词** CRUD（分类、模型族、启用/停用）；预置通用对话/指令问答/RAG 等模板；**一键部署**与**元数据编辑**时可绑定；用户侧消息由推理调用方传入，不在模板中配置；需 `prompt_template:list` 等权限 |
| **模型评估** | **在微调模型或任务 Checkpoint 上发起离线评估**：选择评估集、配置 Prompt/答案字段、最大样本数、Batch、指标（BLEU/ROUGE/准确率/Exact Match/长度比等）、生成参数；**独立评估列表页**（状态筛选、2s 轮询运行中任务）、**评估报告页**（汇总指标、样本预测表）；**模型详情**与**任务详情**双入口；评估完成/失败/取消时**自动推送通知**；当前为模拟推理与模拟指标，结构兼容后续接入真实模型与数据集 |
| **对比评估** | **多模型 A/B 工作台**（`/comparative-eval`）：任务列表（状态/数据集/名称筛选、删除确认、后台灌入进度）；**远程 OpenAI 兼容配置** CRUD 与连通测试；从数据集灌入多模态样本（图/音/视频，`/api/datasets/.../media` 鉴权加载）；**Mock 双路输出**与**三路裁判轴**（基线↔微调、微调↔GT、基线↔GT）；人工评审与报告（样本等权聚合）；基线展示名优先**已选远程配置**（配置名与 API model 去重）。权限：`model:comparative_eval`、`model:eval_review`（提交评审）。**详细说明**：[docs/comparative-evaluation-overview.md](docs/comparative-evaluation-overview.md) |
| **系统监控** | **CPU、内存、磁盘、网络、NVIDIA GPU、传感器**（温度/风扇）；Windows/Ubuntu 兼容；**无 nvidia-smi 时 GPU 数据自动 Mock**；自动刷新 |
| **算力节点** | 支持「同步真实节点」：从服务器 `nvidia-smi` 读取实际节点与 GPU 信息并写入节点表；当前双卡 4090 服务器会识别为 2 张 NVIDIA GPU。任务创建与模型部署可选节点和具体 GPU；列表/详情展示 GPU 占用、当前任务与绑定模型。节点同步与设备状态不会伪造 GPU 数据 |
| **个人中心** | **头像、昵称、手机、邮箱、修改密码**（**密码强度展示**，须**字母+数字组合、大于6位**）；Header 头像下拉（个人设置、退出登录）；**登录用户均可访问，不纳入权限管理** |
| 用户管理 | 手机号、邮箱、角色、**密码**（新增/修改时**密码强度展示**，须**字母+数字组合、大于6位**）；**排序与筛选**（角色、创建人、创建时间范围）、**点击查询**；管理员可见全部，普通用户仅可见自己 |
| 通知管理 | **排序与筛选**（类型、目标、标题、创建时间范围）、**点击查询**；发送/删除；**训练完成/失败自动推送**；**已读/未读**（数据库持久化、跨设备/浏览器同步） |
| 角色权限 | 管理员、研究员、访客；可配置数据范围与权限；细粒度 resource:action 控制；**权限自动收集**（predev/prebuild 扫描前端） |
| **操作审计** | **记录登录、删除、权限变更等关键操作**；数据集上传/删除、任务创建/停止/重试/删除、模型部署/删除、用户/角色/通知增删改；**按资源、操作、操作人、时间范围筛选**；仅管理员可见 |

### 模型能力与调度

本模块实现「多层级模型能力映射」与「能力匹配 + 负载感知调度」，便于按业务场景与能力筛选、推荐模型，并支持语义路由与多模型协作链。

| 子模块 | 说明 |
|--------|------|
| **能力分类** | 维护能力 Taxonomy（如语义解析、文本生成、问答、指令遵循、逻辑推理）。基础模型与微调模型可绑定多个能力标签（code），用于调度检索。 |
| **业务场景** | 维护业务场景（如维修决策、调度指令、手册查询、电报解析）。模型可绑定场景标签，与能力一起构成「任务—场景—能力—模型」映射。 |
| **基础/微调模型扩展** | 模型支持 **显存(GB)**、**量化类型**（无/AWQ/GPTQ）、**硬件类型**（NVIDIA/昇腾）、**能力标签**、**场景标签**、**提示词模板**（微调模型部署或编辑元数据时绑定）。基础模型在新增/编辑时配置调度标签；微调模型在详情中通过「编辑元数据」配置。 |
| **提示词模板** | 独立菜单维护 System 提示词；部署与推理时注入 system 角色，user 内容由业务/推理端自行组织。 |
| **模型调度** | 「模型调度」页提供 **能力调度**：按能力、场景、来源（基础/微调/全部）、最大显存筛选候选模型，并按「已部署优先、显存更小优先」排序，同时展示当前 GPU 负载。 |
| **语义路由** | 同一页提供 **语义路由**：输入业务文本后，根据关键词规则匹配建议的**场景**与**能力**；若规则配置了**模型链**，则返回有序的推荐模型列表（多模型协作链）。未配置模型链时，提示可前往「能力调度」按场景与能力获取推荐。 |
| **语义路由规则** | 在「模型调度」页下方可对 **语义路由规则** 进行增删改：规则包含名称、关键词（逗号分隔）、建议场景、建议能力、**模型链**（按顺序选择基础模型/微调模型）、排序。命中规则后即可返回对应场景、能力与模型链。 |

## 目录结构

```
LLM-manager/
├── backend/
│   ├── app/
│   │   ├── api/              # API 路由
│   │   │   ├── auth.py       # 登录
│   │   │   ├── datasets.py   # 数据集（含下载）
│   │   │   ├── tasks.py      # 训练任务
│   │   │   ├── base_models.py
│   │   │   ├── models.py     # 微调模型
│   │   │   ├── prompt_templates.py   # 提示词模板
│   │   │   ├── evaluations.py   # 模型评估（创建/列表/详情/停止）
│   │   │   ├── comparative_eval.py   # 多模型对比评估（任务/样本/灌入/裁判/报告/远程配置）
│   │   │   ├── capabilities.py / scenarios.py / schedule.py / semantic_router.py
│   │   │   ├── users.py
│   │   │   ├── roles.py      # 角色权限
│   │   │   ├── dashboard.py
│   │   │   ├── notifications.py
│   │   │   ├── system_monitor.py   # 系统硬件监控
│   │   │   └── compute_nodes.py    # 算力节点 CRUD、节点设备状态
│   │   ├── models/           # SQLAlchemy 模型
│   │   │   ├── compute_node.py    # 算力节点表
│   │   │   ├── prompt_template.py   # 提示词模板表
│   │   │   └── model_evaluation.py   # 评估任务表
│   │   ├── services/         # RBAC、权限加载、训练模拟、评估执行、算力采集与调度
│   │   │   ├── device_info.py      # GPU/昇腾设备信息（真实或 Mock 自动切换）
│   │   │   ├── compute_scheduler.py # 任务与节点分配
│   │   │   ├── training_simulator.py
│   │   │   └── evaluation_runner.py  # 评估执行（可换真实推理与指标）
│   │   ├── middleware/       # 中间件
│   │   │   └── logging_middleware.py  # 请求日志
│   │   ├── training_params.py   # 训练参数规格、预设、校验
│   │   ├── training_script.py   # 训练脚本/命令生成
│   │   ├── exceptions.py    # 统一异常处理
│   │   ├── logging_config.py
│   │   ├── permissions.json
│   │   ├── permissions.discovered.json
│   │   └── utils/
│   ├── init_db.py            # 数据库初始化入口
│   ├── run.py
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── views/
│   │   │   ├── Evaluations.vue    # 模型评估列表
│   │   │   ├── EvaluationDetail.vue   # 评估报告
│   │   │   ├── ComparativeEvalList.vue / ComparativeEvalWorkspace.vue   # 对比评估
│   │   │   ├── PromptTemplateManage.vue   # 提示词模板管理
│   │   │   └── ...
│   │   ├── components/
│   │   │   ├── EvaluationForm.vue   # 评估表单（可复用）
│   │   ├── router/
│   │   ├── stores/
│   │   ├── utils/
│   │   └── directives/       # v-permission 等
│   ├── scripts/
│   │   └── collect-permissions.js  # 权限自动收集
│   └── package.json
├── docs/
│   ├── comparative-evaluation-overview.md   # 对比评估：能力、API、数据与权限
│   ├── api-and-cicd.md       # 对外 API 文档与 CI/CD 集成示例
│   ├── gap-analysis-requirements-vs-current.md
│   └── ...
└── README.md
```

## 快速开始（开发环境）

### 1. 后端

```bash
cd backend
.venv\Scripts\activate   # Windows；Linux/macOS 用 source .venv/bin/activate
pip install -r requirements.txt   # 含 psutil，用于系统监控
python init_db.py    # 初始化数据库（表结构、RBAC、默认用户、示例基础模型）
python run.py        # 启动后端，默认 http://localhost:8000
```

### 2. 前端

```bash
cd frontend
npm install
npm run dev          # 启动前端（predev 自动收集权限），默认 http://localhost:5173（代理 /api 到后端）
```

### 3. 登录

- 用户名：`admin`
- 密码：`admin123`

首次启动后端时，`run.py` 也会自动执行 `init_db` 和 `seed_db`，无需单独运行 `init_db.py`。手动执行 `init_db.py` 用于单独初始化或重置数据库。

---

## 部署指南（生产环境）

### 保证前后端调通需要改的配置

| 部署方式 | 要改的配置 | 说明 |
|----------|------------|------|
| **同源部署**（前端静态 + Nginx 反代 `/api` 到后端） | 仅后端 | 在 `backend` 下复制 `.env.example` 为 `.env`，**至少修改 `SECRET_KEY`**；前端不改，请求走相对路径 `/api`，由 Nginx 转发到后端。 |
| **前后端分离**（前端、后端不同域名） | 后端 + 前端 | 后端同上；前端在 `frontend` 下新建 `.env.production`，设置 `VITE_API_BASE_URL=https://你的后端域名`（不要末尾斜杠），再执行 `npm run build`。后端当前 CORS 允许任意来源，可直接调通。 |

**同源部署时 Nginx 必须有的配置**：`location /api { proxy_pass http://127.0.0.1:8000; ... }`。后端监听 `0.0.0.0:8000` 以提供内网推理调用，但防火墙只应向可信内网放行该端口；公网仅通过 Nginx `/inference/` 访问。详见下方 Nginx 示例。

### 环境变量（后端）

在 `backend` 目录下可配置以下环境变量，或创建 `.env` 文件（pydantic-settings 会自动加载）：

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `SECRET_KEY` | JWT 密钥，**生产必须修改** | `llm-finetune-secret-key-change-in-production` |
| `DATABASE_URL` | 数据库连接 | `sqlite+aiosqlite:///./llm_platform.db` |
| `UPLOAD_DIR` | 数据集上传目录 | `./uploads` |
| `MODELS_DIR` | 微调模型存储目录 | `./models` |
| `LOG_DIR` | 日志目录 | `./logs` |
| `LOG_LEVEL` | 日志级别 | `DEBUG` |
| `LOG_MAX_BYTES` | 单日志文件最大字节（轮转） | `10485760` (10MB) |
| `LOG_BACKUP_COUNT` | 轮转保留备份数 | `5` |
| `GPU_ALLOW_MOCK` | 是否允许监控页面在无 GPU 时使用演示数据；生产保持 `false` | `false` |
| `NVIDIA_SMI_PATH` | 可选的 `nvidia-smi` 绝对路径，适用于 systemd PATH 不完整的场景 | 空 |
| `HXPROJECT_ROOT` | 真实模型工程根目录 | `/data/HxProject` |
| `HXPROJECT_RUNNER_CONFIG` | TinyLLaVA Xinference/vLLM 模型配置 | `/data/HxProject/Tinyllava_vllm/run/models.json` |
| `HXPROJECT_XINFERENCE_ENDPOINT` | 后端访问 Xinference 的内网地址 | `http://127.0.0.1:10003` |
| `HXPROJECT_INFERENCE_PROXY_ENDPOINT` | 内网访问平台推理代理的地址；为空时自动使用服务器内网 IP 的 `8000` 端口 | 空 |
| `INFERENCE_API_KEY` | OpenAI 兼容推理入口的 Bearer Token；为空时从 `SECRET_KEY` 稳定派生，生产建议显式设为随机长字符串 | 空 |

### 真实模型与公网推理

Ubuntu 服务器部署时，在 `backend/.env` 配置上述 `HXPROJECT_*` 变量后重启后端。

1. 在「基础模型」点击“添加模型”，系统会读取真实 `models.json`，仅可选择并添加真实存在的模型。
2. 已添加的基础模型会自动显示为「微调模型」中的可部署项，无需手动同步。真实环境中外部完成的训练产物仍需通过平台接入流程入库；当前平台训练任务仍由 `TrainingSimulator` 模拟执行。
3. 在「算力节点」点击“同步真实节点”，读取本机 `nvidia-smi`。双卡 4090 服务器应显示 2 张 GPU。
4. 在「微调模型」执行一键部署/停止；部署调用 `Tinyllava_vllm/run/deploy_multi_models.py` 管理 Xinference/vLLM，在线推理调用 Xinference 的 OpenAI 兼容接口。

已部署模型返回两种真实可调用地址：`internal_endpoint` 是内网平台代理地址，`public_endpoint` 由当前请求的协议、域名和端口动态生成。例如站点 `http://8843843nmph5.vicp.fun:54278/` 对应 `http://8843843nmph5.vicp.fun:54278/inference/v1/chat/completions`。两者都会应用模型绑定的提示词模板，并要求 `INFERENCE_API_KEY`。更换服务器、域名或端口后无需更新数据库，Nginx 将保留的 `Host`/`X-Forwarded-*` 请求头用于自动生成新地址。`sudo bash deploy/deploy.sh` 和 `sudo bash deploy/deploy.sh --update` 都会自动安装或同步包含 `/inference/` 的 Nginx 配置并执行 `nginx -t` 后重载，无需单独手工操作。

```bash
curl -H "Authorization: Bearer <INFERENCE_API_KEY>" \
  http://8843843nmph5.vicp.fun:54278/inference/v1/models
curl -X POST http://8843843nmph5.vicp.fun:54278/inference/v1/chat/completions \
  -H "Authorization: Bearer <INFERENCE_API_KEY>" \
  -H "Content-Type: application/json" \
  -d '{"model":"<serving_name>","messages":[{"role":"user","content":"你好"}]}'
```

`/inference/` 会通过平台后端暴露 OpenAI 兼容推理入口，并自动应用模型部署时绑定的提示词模板。模型列表的“复制内网调用/复制外网调用”会复制包含 Endpoint、Bearer Token 和模型名的完整 `curl` 命令；该 Token 应只交付给获授权的调用方，且不要直接对公网开放端口 `10003`。

**前端（仅前后端分离时需要）**：在 `frontend` 目录下创建 `.env.production`，配置：

| 变量 | 说明 |
|------|------|
| `VITE_API_BASE_URL` | 后端 API 根地址，如 `https://api.example.com`（不要末尾斜杠）。同源部署时不设即可，前端会使用相对路径 `/api`。 |

### 部署步骤

1. **后端部署**

   ```bash
   cd backend
   pip install -r requirements.txt
   python init_db.py    # 首次部署或数据库升级时执行
   # 生产建议使用 gunicorn + uvicorn workers
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

2. **前端构建**

   ```bash
   cd frontend
   npm install
   npm run build       # 输出到 dist/
   ```

3. **前端托管**

   - 将 `frontend/dist` 下的静态文件部署到 Nginx 或其他 Web 服务器
   - 配置反向代理，将 `/api` 转发到后端 `http://localhost:8000`
   - 或使用 `npm run preview` 预览构建结果（需配置 `baseURL` 指向实际后端地址）

4. **目录与权限**

   - 后端启动时会自动创建 `uploads`、`models`、`logs` 目录（若不存在）
   - 确保运行后端进程的用户对项目目录有读写权限

### Nginx 示例

```nginx
server {
    listen 80;
    server_name your-domain.com;
    root /path/to/frontend/dist;
    index index.html;
    location / {
        try_files $uri $uri/ /index.html;
    }
    location /api {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Host $http_host;
        proxy_set_header X-Forwarded-Port $server_port;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
    location /inference/ {
        proxy_pass http://127.0.0.1:8000/inference/;
        proxy_set_header Host $http_host;
        proxy_set_header Authorization $http_authorization;
        proxy_set_header X-Forwarded-Host $http_host;
        proxy_set_header X-Forwarded-Port $server_port;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 3600s;
    }
}
```

---

## 统一异常处理与日志

### 统一异常处理

- **HTTPException**（400/403/404 等）：统一返回 `{"success": false, "code": status, "message": "..."}`
- **请求校验错误**（422）：返回 `message` + `detail` 数组
- **未捕获异常**（500）：记录完整堆栈，对客户端返回「服务器内部错误」

### 请求日志中间件

- **请求开始**：request_id、method、path、query、client、user-agent、content-type、content-length
- **请求结束**：request_id、status、duration（毫秒）
- **异常**：request_id、异常类型、完整堆栈

### 日志配置

- **控制台 + 文件**：同时输出到 stdout 和 `LOG_DIR/app.log`
- **按大小轮转**：单文件默认 10MB，保留 5 个备份（`app.log.1` … `app.log.5`）
- 格式：`时间 | 级别 | 模块:函数:行号 | 消息`
- 默认 DEBUG 级别，可通过 `LOG_LEVEL` 调整
- 已降低 uvicorn、sqlalchemy 的日志噪音

---

## 数据库初始化

`init_db.py` 会依次执行：

1. **init_db()**：创建所有表，并执行字段迁移（如 `created_by` 等新增列）
2. **seed_db()**：创建 RBAC 角色与权限、默认管理员、示例基础模型

运行方式：

```bash
cd backend
python init_db.py
```

输出：`数据库初始化完成：表结构、RBAC、默认用户 admin/admin123、示例基础模型`

后端首次启动时也会自动执行上述逻辑，因此直接 `python run.py` 即可完成初始化。

---

## 训练超参数配置

创建任务时可配置训练超参数，支持分组展示、预设与高级参数折叠：

| 分组 | 参数 |
|------|------|
| 基础参数 | Batch Size、梯度累积步数、训练轮数、最大序列长度 |
| 学习率 | 学习率、预热比例、学习率调度 |
| LoRA / QLoRA | 启用 LoRA、**量化位数**（4bit/8bit QLoRA）、LoRA Rank、LoRA Alpha、LoRA Dropout |
| 评估与保存 | **评估策略**（不评估/按步数/按 epoch）、**评估间隔步数**、**保存间隔步数**、**最多保留 checkpoint 数**、**梯度检查点**、**早停 patience**、**早停监控指标**（eval_loss/train_loss/loss） |
| 高级参数（折叠） | 权重衰减、随机种子、BF16/FP16 混合精度 |

**预设配置：**

- **LoRA 默认**：常用 LoRA 微调参数
- **全量微调默认**：关闭 LoRA，全参数微调
- **轻量微调**：小 batch、少 epoch，适合快速试验
- **QLoRA 4bit**：4bit 量化 + LoRA，显存占用低，适合大模型
- **QLoRA 8bit**：8bit 量化 + LoRA
- **自定义**：手动调整各参数

**显存/时间预估**：创建任务时根据模型大小、样本数、batch、**梯度检查点**等参数实时预估单卡显存、预计步数、预计耗时。API：`GET /tasks/estimate`。

**训练时长**：任务列表与详情展示从训练开始到结束的总用时（如「2分30秒」「1时15分」）。

API：`GET /tasks/training-params-spec` 返回参数规格、分组与预设。

---

## 搜索与筛选

- **点击查询**：数据集、基础模型、任务、微调模型、通知、用户管理均采用「点击查询」模式，输入条件后点击「查询」按钮才发起请求，减少无效请求
- **创建时间范围**：支持按创建时间起止日期筛选
- **创建人**：支持按创建人筛选（下拉显示全部用户，来自 `GET /users/options`）
- **数据集**：额外支持版本、样本数范围等条件

---

## 训练模拟与脚本

训练采用 Mock 模拟器，不执行真实训练脚本，但完整模拟真实流程：

| 步骤 | 说明 |
|------|------|
| 1. 创建任务 | 根据模型、数据集、`training_config` 生成训练命令，存入 `script_command` |
| 2. 执行训练 | 模拟训练过程，生成真实风格的 loss、learning_rate 等 |
| 3. 记录过程 | 模拟 MLflow 格式的 metrics（train_loss、eval_loss、learning_rate）入库 |
| 4. 训练完成 | 在 `MODELS_DIR/task_{id}/` 下生成占位文件：`adapter_config.json`、`adapter_model.safetensors`、`README.md` |
| 5. 定期保存 | 模拟按 `save_steps` 在 `task_{id}/checkpoint-{步数}/` 下创建目录，内含 `checkpoint_meta.json`、`README.md`（断点续训说明） |
| 6. 最佳步数 | 任务表记录 `checkpoint_steps`、`best_checkpoint_step`、`early_stopped_at_step`；输出目录下生成 `best_checkpoint_step.txt` |
| 7. 部署 | 微调模型记录 `path`，结构便于切换为真实 LMFlow/MLflow 数据源 |

- **查看命令**：任务列表/详情中「查看命令」可查看并复制生成的训练脚本
- **模型输出**：训练完成后，`backend/models/task_{任务ID}/` 下可见模拟的 adapter 权重占位文件
- **Checkpoint 与最佳步数（如何验证）**：
  1. 若刚加过新字段，请先执行一次 `cd backend && python init_db.py` 做表结构迁移（已有库会自动补列）
  2. **新建并跑完一个训练任务**（不要用旧任务；旧任务没有 checkpoint 数据）
  3. 模拟步数默认 600（`training_simulator.py` 中 `MAX_SIM_STEPS`），与用户配置的 `save_steps`/`eval_steps` 一致使用，无缩短逻辑
  4. 在 **任务详情** 中应看到：「Loss 曲线」下的最佳 eval/早停说明、竖线标记；「保存的 Checkpoint」区块中的步数列表与「最佳 eval」标签
  5. 在 **backend/models/task_{任务ID}/** 下应看到：按 `save_steps` 生成的 `checkpoint-{步数}` 目录（如 save_steps=500 时有 checkpoint-500），每个目录内有 `checkpoint_meta.json`、`README.md`；根目录下有 `best_checkpoint_step.txt`
- **模型文件下载**：微调模型操作区「下载」下拉可下载 adapter_config.json、adapter_model.safetensors、README.md
- **训练完成通知**：任务完成或失败时，自动向创建者推送通知（出现在通知中心）

---

## 对接真实训练：需修改的模块与要点

当需要对接**真实训练服务器**和**真实模型微调**、把真实训练过程与数据持久化到本平台时，只需改以下模块，其余（前端、任务/模型 API、权限、数据库表结构）可保持不变。

### 1. 训练脚本生成：`backend/app/training_script.py`

- **作用**：根据任务参数生成真实可执行的启动命令（当前已是 HuggingFace/LMFlow 风格）。
- **要改的**：
  - 若使用 **LMFlow / 自研脚本**：把参数名和命令行格式改成你实际用的（如 `--data_path` → `--dataset`，或增加 `--master_port` 等）。
  - **路径**：`model_path`、`dataset_path`、`output_dir`、`val_dataset_path` 必须是真实训练节点能访问的路径（如 NFS、对象存储挂载路径），可从「基础模型」「数据集」表里的路径字段读取或拼成绝对路径。
- **不必改**：前端、任务创建 API 已把 `training_config` 传进来，脚本生成只消费这份配置即可。

### 2. 任务执行入口：`backend/app/services/training_simulator.py` → 换成真实执行器

- **当前**：`TrainingSimulator.run_task` 在进程内异步“模拟”步进，并调用 `db_update_callback` 更新任务状态、进度、loss、日志、checkpoint 列表等。
- **对接真实训练时**：这里不再跑模拟循环，而是：
  - **方式 A（子进程）**：在本机用 `subprocess` / `asyncio.create_subprocess_exec` 执行 `training_script.py` 生成的命令，输出目录设为 `MODELS_DIR/task_{id}`；再起一个异步任务轮询该目录下的 `trainer_state.json`、`training_log.txt` 或你框架的日志/回调，解析进度与 loss，调用现有的 `db_update_callback(task_id, {"progress": ..., "mlflow_metrics": ..., "logs": ..., "checkpoint_steps": ..., "best_checkpoint_step": ...})` 写回数据库。
  - **方式 B（远程作业）**：把生成好的命令提交到 **K8s Job / Slurm / 内部任务队列**，任务提交时把 `task_id`、`output_dir`、回调 URL 等传给训练镜像；训练镜像内脚本在关键步（如每 N 步、或结束时）请求平台提供的 **回调 API**（见下），上报 progress、loss、checkpoint 列表、best_checkpoint_step、早停步数、日志片段等，由回调 API 更新任务表并写库。
- **数据落库**：仍用现有 Task 表字段：`status`、`progress`、`loss_history`、`mlflow_metrics`、`logs`、`checkpoint_steps`、`best_checkpoint_step`、`early_stopped_at_step`、`error_message`、`training_duration_seconds` 等；真实训练进程或回调里把“真实数据”填进同名字段即可，前端无需改。

### 3. 回调 API（若用方式 B）：新增 `backend/app/api/tasks.py` 或单独 router

- **作用**：供训练容器/脚本在运行中或结束时上报状态，避免平台轮询。
- **要做的**：例如新增 `POST /api/tasks/{task_id}/report`，接收 JSON：`progress`、`mlflow_metrics`、`logs`、`checkpoint_steps`、`best_checkpoint_step`、`early_stopped_at_step`、`status`（running/completed/failed）、`error_message` 等；接口内校验 `task_id` 与权限后，调用与当前 `_update_task_callback` 相同的更新逻辑写入 Task 表（可抽成共用的 `update_task_from_training` 函数）。认证可用固定 token 或任务级 secret，放在请求头或 query。

### 4. 路径与存储：`backend/app/config.py`、数据集/基础模型表

- **MODELS_DIR / UPLOAD_DIR**：真实训练时通常改为**共享存储**路径（如 NFS、PVC 挂载），保证 API 进程和训练进程都能读写同一目录；训练脚本里的 `output_dir` 与数据集路径也指向同一存储。
- **数据集**：`Dataset.file_path` 需是训练节点可读的路径（或对象存储 URL，由训练脚本内下载）；创建任务时已把 `dataset_id`、`val_dataset_id` 传给脚本生成器，脚本里只需把 `file_path` 换成真实路径。
- **基础模型**：`BaseModel.source_path` 同理，改为真实权重目录或 HuggingFace 模型 ID；训练脚本中的 `--model_name_or_path` 已从该字段来。

### 5. 训练完成后“真实模型”的落库

- **当前**：模拟器在任务完成时在 `task_{id}/` 下写占位 adapter 文件，并创建一条 `FinetunedModel`，`path` 指向 `MODELS_DIR/task_{id}`。
- **真实训练**：真实训练框架（如 HuggingFace Trainer）会在 `output_dir` 下写出真实 checkpoint 与最终 adapter；你只需保证：
  - 任务结束时仍创建/更新一条 `FinetunedModel`，`path` 指向同一 `MODELS_DIR/task_{id}`（或最终选定的 `checkpoint-{best_step}` 路径，若你希望“最佳步数”作为正式模型路径）；
  - 若用 `load_best_model_at_end`，最终权重通常在 `output_dir` 根目录，与当前设计一致；若希望“最佳”指向 `checkpoint-{best_checkpoint_step}`，可在回调或完成逻辑里把 `FinetunedModel.path` 设为该子目录。

### 6. 小结表

| 模块 | 文件/位置 | 修改内容 |
|------|------------|----------|
| 脚本生成 | `training_script.py` | 按真实框架改参数名与路径；路径用表里/配置里的真实可访问路径 |
| 任务执行 | `training_simulator.py` | 改为真实执行：子进程执行脚本并轮询结果，或提交远程 Job + 回调 |
| 回调上报 | `api/tasks.py` 或新 router | 新增 report 接口，接收训练进程上报，写 Task 表（与现有 callback 逻辑一致） |
| 存储与路径 | `config.py`、Dataset/BaseModel | MODELS_DIR/UPLOAD_DIR 改为共享存储；数据集/模型 path 为训练节点可访问 |
| 完成时写库 | 同 `_update_task_callback` 完成分支 | 真实训练完成后用真实 metrics/checkpoint 列表/best_step 调同一更新逻辑，并写 FinetunedModel |

前端、任务/模型 CRUD、权限、Loss 曲线与 checkpoint 展示、显存预估等**无需改**；只要后端把真实数据写入现有 Task/FinetunedModel 字段，真实训练就会完整体现在平台上并持久化保存。

---

- **训练完成/失败推送**：训练任务结束（成功或失败）时，自动向任务创建者发送系统通知
- **已读/未读**：通知中心支持单条标记已读、全部已读；已读状态存储在 `notification_reads` 表，跨设备、跨浏览器同步

---

## 权限与角色

- **管理员**：全部权限，数据范围 `all`
- **研究员**：数据集/任务/模型等创建、编辑、删除；数据范围 `own`（仅自己创建的）
- **访客**：列表与详情查看，数据范围 `all`

角色与权限可在「角色权限」页面配置（需 `role:list` 权限）。

### 权限自动收集

- 前端通过 `hasPermission()`、`meta.permission`、`v-permission` 使用权限码
- `npm run dev` 会执行 `predev`，`npm run build` 会执行 `prebuild`，自动运行 `scripts/collect-permissions.js`
- 扫描 `.vue`、`.js` 中的权限引用，输出到 `backend/app/permissions.discovered.json`
- 后端 `permission_loader` 合并 `permissions.json` 与 `permissions.discovered.json`，新增页面权限自动纳入管理

---

## 系统监控

系统监控页面（需 `system_monitor:view` 权限）实时展示硬件性能：

| 模块 | 内容 |
|------|------|
| 系统信息 | 操作系统、主机名、架构、处理器、启动时间、进程数、负载（Linux） |
| CPU | 总体/每核使用率、物理核/逻辑核、主频 |
| 内存 | 总量、已用、可用、使用率 |
| Swap | 总量、已用、可用（Linux） |
| 磁盘 | 分区挂载、容量、使用率、读写统计 |
| 网络 | 收发字节、收发包数、错误与丢包 |
| NVIDIA GPU | 显存、利用率、温度、功耗（需安装 nvidia-smi） |
| 传感器 | 温度、风扇转速（视系统支持） |

- 支持 **Windows** 与 **Ubuntu**
- 支持自动刷新（默认 5 秒）与手动刷新
- **GPU 数据**：有 nvidia-smi 时使用真实数据，无则自动返回 Mock（便于无卡开发/演示）；仪表盘与算力节点「设备状态」同源

---

## 算力资源管理与调度

平台支持算力池/节点管理、任务与节点绑定，以及从真实服务器同步节点和 GPU 信息。

| 功能 | 说明 |
|------|------|
| **算力节点** | 点击“同步真实节点”后，从当前服务器发现节点、GPU 厂商、GPU 数量与实时状态；可继续维护名称、标签和状态。 |
| **GPU 级占用聚合** | 节点列表/详情聚合：`gpu_used / gpu_total`、占用的 GPU 索引列表、当前运行任务、绑定模型；详情按每张 GPU 单独展示其占用的任务/模型；`GET /api/compute-nodes/{id}/gpu-usage` 提供前端"选具体 GPU"使用。 |
| **设备状态** | 节点「设备状态」仅读取实际 `nvidia-smi` / `npu-smi` 数据；采集失败会返回错误，不以模拟数据替代。 |
| **任务分配** | 创建任务时可选「算力节点」+「具体 GPU 索引」（不选则自动分配）：调度器在在线节点中按卡数、标签、厂商选择节点并写入 `assigned_node_id`；选择具体 GPU 时校验越界与数量匹配，写入 `assigned_gpu_indexes`；任务列表与详情展示分配节点 + 具体 GPU。 |
| **模型部署** | `POST /api/models/{id}/deploy` 调用真实 Xinference/vLLM runner，`undeploy` 终止对应模型；列表/详情展示内网与动态外网 Endpoint、源训练任务、占用资源和最近推理结果。 |

详见 `docs/compute-resource-management-implementation.md`。

**推理部署与网关（5.1/5.3 骨架）**

- **部署与节点 + GPU 绑定**：微调模型表新增 `deployed_node_id`、`deployed_gpu_indexes`、`last_inference_at/prompt/result`；部署时可选算力节点 + 具体 GPU 索引，endpoint 按节点 host 生成；列表/详情展示「Endpoint / 源训练任务 / 占用资源 (GPU) / 推理测试结果」。
- **网关路由**：`POST /models/{id}/chat` 按模型部署信息校验节点在线，仅在线时返回 Mock 并带 `routed_node_id`、`routed_node_name`；节点离线返回 503；调用结果自动写回模型最近一次推理记录。
- **前端**：部署弹窗可选节点 + 具体 GPU（已占用与未指定节点时禁用）；推理测试结果展示「网关路由至节点」并刷新模型最近推理回显；模型列表增加 Endpoint / 来源任务 / 占用 GPU / 推理结果 四列。

## API 文档

- **交互式文档**：启动后端后访问 `http://localhost:8000/docs`（Swagger UI）或 `http://localhost:8000/redoc`（ReDoc）
- **对外 API 与 CI/CD**：完整接口清单、认证说明、请求/响应示例及 Shell/Python 集成示例见 [docs/api-and-cicd.md](docs/api-and-cicd.md)

---

## 更新记录

### 2026-09-04

**真实模型、真实算力与外网推理 Endpoint**

- 基础模型在点击添加时读取 `/data/HxProject/Tinyllava_vllm/run/models.json`，仅允许添加真实存在的候选项；删除不会修改服务器模型文件。
- 已添加的基础模型会自动作为可部署项显示在微调模型列表；真实部署、停止部署和在线推理接入 Xinference/vLLM。平台训练任务仍为模拟训练，外部完成的训练产物需通过平台接入流程入库。
- 算力节点支持同步真实服务器节点和 GPU；双卡 4090 环境会按实际 `nvidia-smi` 结果识别为 2 卡，不再生成节点模拟数据。
- 模型列表和详情展示内网与外网 Endpoint；外网地址由 Nginx 转发头动态生成，站点迁移到其他域名或端口后自动生效。新增 `/inference/v1` OpenAI 兼容入口，生产环境需自行配置访问控制。

### 2026-06-30

**算力 GPU 级绑定与微调模型 endpoint/源任务/推理结果展示**

- **数据模型**：`Task` 新增 `assigned_gpu_indexes`；`FinetunedModel` 新增 `deployed_gpu_indexes`、`last_inference_at` / `last_inference_prompt` / `last_inference_result`；`database.py` 自动迁移补列。
- **训练任务**：`POST /api/tasks` 接收 `assigned_gpu_indexes`（要求与 `assigned_node_id` 配套，长度 = `gpu_count`，校验越界）；列表/详情返回 `assigned_gpu_indexes`。任务管理页列表/详情新增「分配 GPU」列；创建表单选节点后调用 `/api/compute-nodes/{id}/gpu-usage` 渲染 GPU 多选（占用 / 超额自动禁用）。
- **微调模型**：`POST /api/models/{id}/deploy` 支持 `gpu_indexes`，`undeploy` 同步清空；`POST /api/models/{id}/chat` 自动持久化最近一次 prompt/result/时间。列表/详情新增 Endpoint、源训练任务（含任务名跳转）、占用资源 (GPU)、推理测试结果四列/字段；部署弹窗复用 GPU 多选交互。
- **算力节点**：列表/详情新增 `gpu_total` / `gpu_used` / `gpu_used_indexes` / `active_task_count` / `deployed_model_count` / `active_tasks` / `deployed_models`；详情按每张 GPU 展示占用任务/模型；新增 `GET /api/compute-nodes/{id}/gpu-usage`；`/options` 同时返回占用情况方便前端。
- **文档**：同步 `docs/api-and-cicd.md`、`docs/compute-resource-management-implementation.md`、`docs/gap-analysis-requirements-vs-current.md`。

### 2026-03-24

**多模型对比评估（Comparative Eval）**
- 侧栏「对比评估」：任务列表与工作台；数据集灌入、Mock 双路推理与三路裁判轴、人工评审、报告导出；远程 LLM 配置（OpenAI 兼容）；多模态媒体走数据集媒体 API。
- 任务 **状态**（就绪 / 灌入中 / 失败）、列表筛选与删除；新建带数据集时 **后台灌入**（先提交任务再排队，避免 SQLite 会话未提交导致卡住）。
- 演示数据：`demo-comparative-001`；种子数据集「多模态对比评估演示集(50条)」（含视频样本，见 `backend/app/services/seed_multimodal_dataset.py`）。
- 设计文档：`docs/comparative-evaluation-overview.md`。

### 2026-03-04

**登录页与「记住我」**
- **记住我**：登录页增加「记住我」复选框（默认勾选）；勾选时 token/用户名/角色写入 localStorage，关闭浏览器后仍保持登录；不勾选时写入 sessionStorage，关闭浏览器后需重新登录
- **登录后跳回原页**：未登录访问某页时跳转到 `/login?redirect=原路径`，登录成功后自动跳回该页，避免固定跳到仪表盘
- **体验**：进入登录页自动聚焦用户名框；用户名/密码框支持 autocomplete 便于密码管理器填充；用户名与密码框均支持回车提交；登录框响应式宽度与小屏内边距；登录框入场淡入上移动画

### 2026-03-02

**数据集、验证集展示**
- 任务管理：列表新增「数据集」「验证集」列，详情中增加对应字段；`list_tasks`、`get_task` 返回 `dataset_name`、`val_dataset_name`
- 微调模型：列表新增「数据集」「验证集」列（通过 `task_id` 关联），详情中增加对应字段；`list_models`、`get_model` 返回 `dataset_name`、`val_dataset_name`

**在线推理测试**
- 后端：新增 `POST /models/{id}/chat`，请求体 `{"prompt": "..."}`，返回 `{"content": "...", "model": "...", "prompt": "..."}`；当前为模拟响应，接入 vLLM 等推理服务后可改为真实调用
- 前端：列表操作列、详情弹窗底部新增「推理测试」按钮；点击打开弹窗，输入 prompt → 发送 → 展示模型回复

**训练/验证集划分**
- 自动划分：新增参数 `train_split_ratio`（不划分 / 95:5 / 90:10 / 85:15 / 80:20），训练脚本生成 `--train_split_ratio`
- 按文件指定：新增可选字段 `val_dataset_id`，可单独选择验证集；选择后优先于 `train_split_ratio`，训练脚本生成 `--eval_data_path`；验证集不可与训练集相同
- 当已按文件指定验证集时，「训练/验证集划分」置灰并提示「（已按文件指定验证集时无效）」
- 验证集标签旁增加问号图标，hover 提示说明

**训练时长**
- Task 新增 `training_started_at`、`training_duration_seconds`；状态变为 running 时记录开始时间，完成/失败时计算总时长
- 列表与详情展示训练时长（如「2分30秒」「1时15分20秒」）

**动态页面标题**
- 各路由增加 `meta.title`，路由切换后设置 `document.title`，格式：「{页面名称} - LLM 微调平台」

**权限**
- 推理测试：新增 `model:inference` 权限，列表/详情「推理测试」按钮需此权限；`POST /models/{id}/chat` 接口校验
- 模型下载：新增 `model:download` 权限，列表「下载」下拉需此权限；`GET /models/{id}/download` 接口校验
- 新增 Cursor 规则 `.cursor/rules/permission-workflow.mdc`：约定新增页面/按钮时的权限配置流程（前端 hasPermission、后端 require_permission、permissions.json、rbac.py、collect-permissions）

**操作审计**
- 新增「操作审计」菜单与列表页：记录登录、注册、数据集上传/删除、任务创建/停止/重试/删除、基础模型/微调模型增删改与部署、用户/角色/通知增删改等关键操作
- 后端：`audit_logs` 表与 `AuditLog` 模型，`log_audit` 写入工具，`GET /api/audit` 分页查询（按资源、操作、操作人、时间范围筛选）；权限 `audit:list`，仅管理员可见

**个人中心**
- 个人中心页：头像上传（jpg/png/gif/webp，≤5MB）、昵称/手机/邮箱、修改密码（需原密码；**密码强度展示**，须**字母+数字组合、大于6位**）；账号信息展示角色与注册时间
- Header 右侧改为头像 + 显示名（昵称优先） + 下拉菜单：个人设置（跳转个人中心）、退出登录
- 后端：User 表新增 `avatar`、`nickname`；`GET /users/me`、`GET /users/me/avatar`、`PUT /users/me`（multipart 支持头像与资料）；个人中心**不纳入权限管理**，仅需登录即可访问

**实验与可复现**
- **实验分组**：实验表与任务 `experiment_id`；实验 CRUD、按实验查看任务列表；任务创建/列表支持选择实验分组
- **实验对比**：按实验或数据集筛选任务，表格展示多 run 的超参摘要与指标（train/eval loss）对比
- **任务模板**：模板表存储 config（source_type、source_id、dataset_id、训练超参等）；模板 CRUD；创建任务时可「保存为模板」、从模板创建（`/tasks?fromTemplate=id`）；实验与可复现页三 Tab：实验分组、实验对比、任务模板

**API 权限加固**
- `GET /tasks/training-params-spec`、`GET /tasks/estimate` 改为 `require_permission("task:create")`，仅可创建任务的用户可调用
- `GET /users/options`：有 `user:list` 返回全部用户，否则仅返回当前用户，避免信息泄露
- 权限审计报告见 `backend/API_PERMISSION_AUDIT.md`

**Bug 修复**
- 详情弹窗中创建人、数据集、验证集显示不全：后端 `scalar_one_or_none()` 返回标量时误用 `[0]` 导致只返回首字符，已修复
- 前端详情 `el-descriptions` 增加 `full-content` 样式、`label-width`，确保长文本完整显示
- **评估报告 500**：GET 评估详情时 `select(Dataset.name)` 的 `scalar_one_or_none()` 返回标量（字符串），误用 `d.name` 导致 AttributeError；已改为按标量使用，并统一日期/进度/eval_config 序列化（`_serialize_dt`、`_safe_float`、`_safe_json_loads`）

**模型评估**
- **功能**：在已完成的微调模型或任务 Checkpoint 上选择评估集，发起离线评估，产出 BLEU/ROUGE/准确率/Exact Match/长度比等报告；支持样本级预测对比
- **后端**：表 `model_evaluations`；API `POST/GET /api/evaluations`、`GET /api/evaluations/{id}`、`POST /api/evaluations/{id}/stop`；`GET /api/models/{id}/evaluations`、`GET /api/tasks/{id}/checkpoints`；权限 `model:evaluate`；评估执行器 `evaluation_runner.py`（当前模拟数据与推理，可替换为真实模型与指标）
- **前端**：独立「模型评估」列表页（状态筛选、运行中 2s 轮询）、评估报告页（汇总指标、样本预测表）；可复用表单组件 `EvaluationForm`（Prompt/答案字段、最大样本数、Batch、指标、生成参数）；模型详情「发起评估」、任务详情 Checkpoint 区「评估」双入口；侧栏菜单「模型评估」（需 model:evaluate）
- **通知**：评估完成/失败/取消时向创建者推送通知
- **设计文档**：`docs/model-evaluation-design.md`

**404 与面包屑**
- 无效路由展示友好 404 页（文案 + 返回首页），沿用主布局
- 主布局内容区上方增加面包屑，按 `route.matched` 与 `meta.title` 生成，与真实多级路由一致

### 2026-03-03

**登录错误提示**
- 修复：API 返回「用户名或密码错误」时，前端不再误展示「登录已过期」，改为正确展示后端返回的 `message`/`detail`
- 前端：401 区分登录/注册接口与其它接口；登录/注册 401 仅展示后端文案、不登出不跳转；其它接口 401 登出并跳转登录页，优先展示后端文案；错误文案统一从 `data.message ?? data.detail` 读取以兼容后端
- 后端：token 相关 401 文案优化为「登录已过期或认证无效，请重新登录」「登录已过期，请重新登录」「用户不存在或已失效，请重新登录」

**数据集样本数**
- 上传时改为解析文件**真实统计**行数/样本数，替代原先按 `size//200` 的估算
- 支持格式：`.jsonl` 非空行数、`.json` 数组长度、`.csv` 数据行数、`.txt` 非空行数；解析失败时回退为估算

**生产部署与前后端调通**
- README 新增「保证前后端调通需要改的配置」：同源部署（仅改后端 .env + Nginx 反代 /api）与前后端分离（前端 .env.production 配置 `VITE_API_BASE_URL`）
- 前端 `request.js` 支持 `VITE_API_BASE_URL`，未设置时使用相对路径 `/api`

**训练参数：评估策略、保存策略、梯度检查点、早停**
- **评估策略**：`eval_strategy`（no/steps/epoch）、`eval_steps`；训练脚本生成 `--evaluation_strategy`、`--eval_steps`；模拟器按配置做评估点
- **保存策略**：`save_steps`、`save_total_limit`；脚本生成 `--save_steps`、`--save_total_limit`；模拟器每 `save_steps` 步写入 checkpoint 目录
- **梯度检查点**：`gradient_checkpointing`；脚本生成 `--gradient_checkpointing True`；显存/时间预估考虑该参数（显存约 ×0.72、每步时间 ×1.2）
- **早停**：`early_stopping_patience`、`early_stopping_metric`；脚本生成 `--load_best_model_at_end`、`--metric_for_best_model`、`--greater_is_better`、`--early_stopping_patience`；模拟器在连续 N 次评估无提升时提前结束
- 前端：新增「评估与保存」参数分组；预设 QLoRA 4bit/8bit 含上述默认值；任务详情参数表与创建表单支持新参数

**Checkpoint 与最佳步数（断点续训 / 选最佳步）**
- **任务表**：新增 `checkpoint_steps`（JSON 数组）、`best_checkpoint_step`、`early_stopped_at_step`；DB 迁移在 `init_db` 中自动执行
- **模拟器**：每 `save_steps` 在 `models/task_{id}/checkpoint-{step}/` 下创建目录（`checkpoint_meta.json`、`README.md`）；任务结束时写入 `best_checkpoint_step.txt` 并回填上述三字段
- **任务详情**：Loss 曲线增加竖线「最佳 eval」「早停」及图例说明；新增「保存的 Checkpoint」区块（步数标签 + 最佳 eval 高亮）
- **训练脚本注释**：生成命令末尾说明断点续训（`--resume_from_checkpoint`）与选最佳步数的用法

**模拟步数与逻辑**
- 模拟最大步数改为 600（`MAX_SIM_STEPS`），每步休眠 0.08s；不再对「短模拟」做 save/eval 间隔缩短，完全按用户配置的 `save_steps`/`eval_steps` 运行

**对接真实训练说明**
- README 新增「对接真实训练：需修改的模块与要点」：列出 `training_script.py`、`training_simulator.py`、回调 API、存储路径、完成时写库等需改点，前端与表结构无需改

**微调模型详情**
- 模型详情从关联任务带出 `checkpoint_steps`、`best_checkpoint_step`、`early_stopped_at_step`；展示「来源任务」链接、Loss 曲线最佳/早停竖线、「保存的 Checkpoint」区块（与任务详情一致）

**Checkpoint 下载**
- 后端：`GET /api/tasks/{task_id}/checkpoint/{step}/download` 将对应 checkpoint 目录打包为 zip 返回（需 `task:view`）
- 前端：任务详情与微调模型详情的「保存的 Checkpoint」中，每个步数旁增加「下载」按钮（任务页需 `task:view`，模型页需 `model:download`），点击下载 `checkpoint-{step}.zip`

**密码强度（个人中心与用户管理）**
- 个人中心修改密码、用户管理新增/编辑用户设置密码时：**实时显示密码强度**（进度条 + 弱/中/强/很强）
- 密码规则：**必须字母与数字组合，且大于6位**；前端 `utils/password.js` 提供强度计算与校验，后端 `auth.validate_password_strength` 在修改/创建/更新用户密码时统一校验

**算力资源统一管理与调度（Phase 2–4）**
- **算力节点**：新增「算力节点」菜单与 CRUD 页（列表、筛选、新增/编辑/删除、查看详情、设备状态）；节点表 `compute_nodes`（name、host、port、vendor、device_count、labels、status、capacity、last_heartbeat_at）；API `/api/compute-nodes`（list/options/get/stats/create/update/delete）；权限 `compute_node:list|view|create|edit|delete`（研究员全权限，访客可 list/view）；首次启动种子「本地节点」
- **设备信息与 Mock**：`services/device_info.py` 提供 `get_nvidia_gpu_info(allow_mock=True)`、`get_ascend_info(allow_mock=True)`、`get_device_info(vendor)`；无 nvidia-smi 时返回 Mock GPU 数据，有则自动真实；系统监控与仪表盘 GPU 统一走该逻辑；仪表盘 GPU 卡片无卡时显示 Mock 角标
- **任务与调度**：Task 表新增 `assigned_node_id`；创建任务时可选指定节点或由 `compute_scheduler.find_node_for_task` 自动分配（按卡数、在线、标签、厂商）；任务列表与详情返回并展示「分配节点」；创建表单增加「算力节点」下拉（不指定则自动分配）
- **异构算力**：节点支持厂商 `nvidia` / `ascend`；节点设备状态按 `vendor` 调用对应采集（昇腾当前为 Mock，可接 npu-smi）；实施方案见 `docs/compute-resource-management-implementation.md`

**推理部署与网关（5.1/5.3 骨架）**
- **部署与节点绑定**：FinetunedModel 新增 `deployed_node_id`；`POST /models/{id}/deploy` 支持请求体 `{ node_id }`，可选算力节点，endpoint 按节点 host/port 生成；停止部署时清空 `deployed_node_id`；列表/详情返回 `deployed_node_name`
- **网关路由与自愈**：`POST /models/{id}/chat` 若已部署且绑定节点，则校验节点 `status=online`，离线返回 503；在线时返回 Mock 并带 `routed_node_id`、`routed_node_name`；前端推理测试展示「网关路由至节点」
- **前端**：部署改为弹窗可选算力节点；模型列表增加「部署节点」列；详情展示部署节点；MainLayout 补全 Loading 图标导入，修复菜单切换报错；deploy API 参数顺序修复（request 必填置于 body 前）
