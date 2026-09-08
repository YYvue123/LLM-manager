# 模型评估体系说明（离线单模型评估 + 多模型对比评估）

本文档概括当前平台内与「模型评估」相关的**整体能力**、**数据打通方式**、**权限**与**扩展点**，便于产品、研发与运维对齐。

---

## 1. 功能全景

### 1.1 离线单模型评估（原有）

- **入口**：侧栏「模型评估」→ `/evaluations`。
- **对象**：单个**已部署的微调模型** + 平台内**数据集**（`datasets` 表，对应上传文件）。Checkpoint 需先部署为微调模型后再评估。
- **能力**：异步跑一轮评估（**已部署模型调用真实 Xinference 推理**，指标为 BLEU/ROUGE 等启发式实现），产出 `report`、逐条 `sample_results`；可停止任务。未部署模型会在创建时拒绝。
- **主要 API**：`/api/evaluations`（创建、列表、详情、停止）。
- **权限**：`model:evaluate`。
- **设计参考**：`docs/model-evaluation-design.md`。

### 1.2 多模型对比评估（Comparative Eval）

- **入口**：侧栏「对比评估」→ `/comparative-eval`，任务工作台 `/comparative-eval/:taskId`。
- **核心思想**：**同一条输入**上挂**两路输出**（接口角色名仍为 `baseline` / `finetuned`，便于裁判与存量数据兼容）。**典型业务语义**：**`baseline` = 远程强模型（如 GPT-4o）**，**`finetuned` = 平台内待评估的微调模型**；亦可选「基线也用平台内另一条微调模型」做消融。
- **能力摘要**：
  - 与平台 **数据集**、**微调模型记录**（`finetuned_models`）**打通**：`finetuned_model_id` 绑定待评估模型；基线为远程时可绑定 **`remote_llm_config_id`**（OpenAI 兼容配置表），并保留 **`remote_reference_label` / `remote_reference_config_json`** 作展示与扩展；支持对已有任务 **重新从数据集灌入**。
  - 多模态输入/输出与 **Ground Truth** 以 **JSON** 存放（如 `text`、`image`、`audio`、`video` 及 `_eval_meta` 分类信息）；媒体路径可解析为 **`GET /api/datasets/{id}/media/{相对 UPLOAD_DIR 路径}`**（鉴权同数据集查看，防路径穿越）。
  - **双路推理**：绑定**已部署微调模型**与**远程配置**（或另一条已部署平台模型）时调用真实推理写入 `eval_outputs`；未绑定真实后端时回退 Mock。逐条 **自动指标**（规则型 BLEU/ROUGE 等，按条写入 `eval_metrics`）。
  - **Mock LLM 裁判**：每条样本可有多条 **pairwise**，按 **`eval_judgements.axis`** 区分维度（见下文）；支持一键重算。
  - **人工评审**：工作台始终展示「已有的人工评审」区块；无记录时红色空态提示「还未提交评审」。
  - **报告**：核心指标（**微调胜率仅统计「基线 vs 待评估微调」主轴**）、按类别分布、Bad cases；支持 **JSON 导出**。
  - **工作台左侧样本列表**：筛选器 **中文 `label`**（折叠后仍显示中文）；每条带 **全局序号**（跨页连续：`(page-1)*page_size + index + 1`）；与 **人工评审同一行** 展示筛选语义标签（**未人工 / 微调落败 / 高错误 / Bad case**）及与顶部筛选器一致的 **图标**；另附 **LLM·基线↔微调**、**LLM·微调↔GT** 两行，与详情一致。
  - **工作台右侧详情分区（背景色区分）**：**输入**单独一行（浅渐变底）；**参考答案、远程大模型输出、待评估微调输出** 三列 **同一行** 对照（绿 / 蓝 / 橙浅底分栏）；**LLM 裁判（pairwise）** 单独一行（浅灰底）。顶部「状态摘要」与左侧列表字段一致。
  - **媒体交互**：图片使用 **Element Plus 预览**（点击放大）；音视频 **内嵌 controls 可点播放**，并提供 **「放大播放 / 弹出播放」** 打开对话框大屏播放；走 `/api/datasets/.../media/...` 的媒体仍经 **带 JWT 的 fetch → Blob URL** 加载。
  - **人工评审时间线**：每条记录带 **序号**（1、2、3…）。
  - **任务列表**：可按 **任务状态**、**绑定数据集**、**名称关键字** 筛选；操作列 **删除** 需二次确认，级联删除样本与评审数据。
- **主要 API**：`/api/comparative-eval/...`（见第 4 节）。
- **权限**：
  - `model:comparative_eval`：列表（含筛选）、详情、样本、报告、**删除任务**、创建/灌入、Mock 裁判、远程配置等。
  - `model:eval_review`：**提交人工评审**。
  - 访客角色仅含 `model:comparative_eval`，**不能**提交人工评审。

---

## 2. 数据与「打通」说明

### 2.1 表结构（对比评估）

| 表名 | 作用 |
|------|------|
| `remote_llm_configs` | OpenAI 兼容远程配置：`name`、`base_url`、`api_key`、`model`、`extra_headers_json`；支持 **测试连通** |
| `eval_tasks` | 评估任务；含 `dataset_id`、`finetuned_model_id`、`baseline_model_id`（仅当基线为平台内微调时）、`remote_llm_config_id`、`remote_reference_label`、`remote_reference_config_json`、`created_by`、`ingest_config_json`、`model_names_json`、**`status`**（`ready` / `ingesting` / `failed`）、**`status_message`**（失败原因等） |
| `eval_samples` | 逐条样本：`input_json`、`ground_truth_json` |
| `eval_outputs` | 某 `model_name` 对应该样本的输出 + `latency` / `tokens` |
| `eval_metrics` | 挂在某条 `eval_output` 上的自动指标 |
| `eval_judgements` | LLM 裁判 pairwise（A/B/tie）；**`axis` 区分裁判维度**（见 2.5） |
| `eval_human_reviews` | 人工评审 |
| `eval_summary` | 按任务与模型聚合的汇总行（胜率等 **仅计主轴**） |

模型定义见：`backend/app/models/comparative_eval.py`、`backend/app/models/remote_llm_config.py`。

### 2.2 LLM 裁判维度（`eval_judgements.axis`）

| `axis` 取值 | 含义（pairwise） | 胜者语义（示意） |
|-------------|------------------|------------------|
| `baseline_vs_finetuned` | **基线** vs **待评估微调** | A=基线胜，B=微调胜；**报告中的「微调胜率」仅统计本轴** |
| `finetuned_vs_reference` | **待评估微调输出** vs **Ground Truth**（数据集参考答案；`model_b` 存为字面量 `reference`） | A=微调相对 GT 更优，B=更接近参考答案 (GT) |
| `baseline_vs_reference` | **基线** vs **Ground Truth** | A=基线相对 GT 更优，B=更接近参考答案 (GT) |

说明：**Ground Truth** 来自灌入时的目标字段（如 `output` 或多模态对象），**不是**模型推理的原始 log；与「待评估微调」对比即衡量微调输出与标准答案的对齐程度。

`GET /comparative-eval/meta` 中的 `judge_axes` 提供上述维度的中文说明，供前端展示。

### 2.3 样本列表与详情状态对齐

`GET /tasks/{task_id}/samples` 每条返回（节选）：

- `human_reviewed`、`human_review_count`、`human_high_error`（低分 ≤2 或幻觉/安全类标注）
- `llm_main_winner_label`：主轴 `baseline` / `finetuned` / `tie` / `null`（无裁判数据）
- `llm_finetuned_vs_gt_label`：`finetuned` / `ground_truth` / `tie` / `null`
- 兼容字段：`judge_winner`、`judge_winner_label`（同主轴）

详情页顶部「状态摘要」与左侧列表使用 **同一套** 文案与图标规则，并在人工状态 **同一行** 展示与 **筛选器** 对应的标签（未人工 / 微调落败 / 高错误 / Bad case），避免「未人工评审却只见 LLM 平局」的语义混淆；LLM 两行分别对应 **基线↔微调**、**微调↔GT**。

### 2.4 与数据集打通

- 创建任务时若指定 **`dataset_id`**，后端会读取该数据集在磁盘上的文件（与数据集模块一致：支持 **`.jsonl` / `.json` / `.csv` / `.txt`**）。
- 通过 **`ingest`** 配置解析字段（默认 `prompt_field=instruction`，`target_field=output`），可选 **`image_field`**；灌入逻辑可将 `input_image` / `input_audio` / `input_video` 及多模态 `output` 解析为带 **`/api/datasets/{id}/media/...`** 的 URL；字段值为 **`http(s)` 绝对地址** 时 **原样保留**（便于无本地文件时的可播视频 URL）（见 `comparative_eval_ingest.py`）。
- **`max_samples`**：最多灌入条数（1–500），防止超大文件拖垮单次请求。
- **`run_mock_inference`**：为 `true` 时生成双路输出。若任务绑定了已部署微调模型与远程配置（或平台基线模型），则调用真实推理；否则回退 Mock。为 `false` 时只写入样本。

灌入逻辑见：`backend/app/services/comparative_eval_ingest.py`。

**注意**：`POST /tasks/{id}/ingest-from-dataset` 会 **删除** 该任务下已有样本、输出、裁判与 **人工评审**（避免与旧 `sample_id` 不一致），再按新数据集重建。

### 2.5 与微调模型 / 远程基线打通

- **`finetuned_model_id`**：可选，指向待评估的 **`finetuned_models.id`**；接入真实推理时据此解析 `path` 或 `endpoint`。
- **`baseline_model_id`**：可选；**仅当**基线也采用平台内某条微调记录时填写。若为空，则表示基线为 **远程大模型**，展示名来自 **`remote_reference_label`** 或所选 **`remote_llm_config`** 名称。
- **`remote_llm_config_id`**：可选，指向 **`remote_llm_configs`**；列表/工作台可 **CRUD + 测试连通**（`POST /remote-llm-configs/{id}/test`）。
- Mock 阶段：仅当未绑定已部署模型与远程配置时，双路输出仍为规则模拟。绑定真实后端后写入真实 `eval_outputs`，人工评审与报告结构不变。

### 2.6 演示数据

- **何时写入**：`seed_demo_comparative_eval_if_empty` 仅在 **`eval_tasks` 中尚无任何任务** 时创建演示任务 `demo-comparative-001`（与平台数据集无绑定）；演示样本含 **三条裁判轴**，部分样本带 **公网可播短媒体**（视频为 **MDN CC0 示例 H.264 MP4** `flower.mp4`，主流浏览器 `<video>` 兼容性好；另有 MDN 示例音频、Picsum 图等）。实现文件：`backend/app/services/comparative_eval_service.py`（常量 `DEMO_TASK_ID`、`DEMO_PUBLIC_VIDEO`）；启动时 `init_db` 与对比评估 API 的 `_ensure_demo_seeded` 都会尝试执行种子逻辑。
- **本地仍是旧演示、想换成带可播视频的新演示**：在 **对比评估任务列表** 删除 `demo-comparative-001`（及子数据会随外键级联清理，视库实现而定）；**若删除后仍存在其他对比评估任务，不会自动再种子**。需保证 **`eval_tasks` 为空**（仅删演示任务、且无其他对比任务）后 **重启后端**，下次启动/初始化时会重新写入新版演示。数据库文件默认见 **`DATABASE_URL`**（常为 `sqlite+aiosqlite:///./llm_platform.db`，相对 **启动后端的当前工作目录**，一般为 `backend/llm_platform.db`），可在环境变量或 `backend/app/config.py` 中修改。
- 另可通过 `init_db` / `seed_db` 写入或 **升级** 多模态演示数据集 **「多模态对比评估演示集(50条)」**（`backend/app/services/seed_multimodal_dataset.py`）：本地 **png / wav**；若本机有 **ffmpeg** 则额外生成 **`clip.mp4`**。**每 5 条样本中约 2 条含视频**：`modality` 为 **纯 `video`** 或 **`image+audio+video`**；无本地 mp4 时视频字段为 **公网 H.264 MP4 URL**（与内置对比演示一致）。数据集记录 **`version`** 为 `v1.1-mm-video` 时视为已升级；版本变化时启动种子会 **重写** JSONL 与资源目录。与上述 `demo-comparative-001` 演示任务相互独立。

### 2.7 入库与「报告/分布」是否持久化

| 前端展示内容 | 是否入库 | 说明 |
|--------------|----------|------|
| 样本输入 / GT / 两路模型输出 / 自动指标 | **是** | `eval_samples`、`eval_outputs`、`eval_metrics`；真实推理接入后应 **仍写入相同 JSON 形状**（`output_json` 多模态字段等） |
| 多轴 LLM 裁判 | **是** | `eval_judgements`（含 `axis`）；真实 Judge 应按相同轴约定写入 |
| 人工评审 | **是** | `eval_human_reviews`；提交即落库 |
| 任务级汇总 `eval_summary` | **是** | 由 `recompute_summary` 根据裁判与人工评审 **重算写入** |
| 「报告与分布」页核心指标、按类别分布、Bad cases 列表 | **多数为即时聚合** | `GET .../report` 在服务端根据当前库内 `eval_samples` / `eval_judgements` / `eval_human_reviews` **现场统计**，**不单独存一张「报告快照表」**（导出 JSON 即为该次计算结果） |

接入真实模型与数据时：**只要**仍向上述表写入与当前约定一致的结构（含 `axis`、多模态 JSON），前端列表/详情/报告维度会与现在一致。若新增字段或新裁判轴，需同步扩展模型、灌入/Judge 逻辑与前端展示。

### 2.8 报告与 `eval_summary` 中的人工分 / 幻觉率（样本等权）

多人对 **同一条样本** 多次提交人工评审时，任务级 **`avg_score`** 与 **`hallucination_rate`**（`GET .../report` 的 `core_metrics` 以及 `recompute_summary` 写入的 `eval_summary`）采用 **样本等权**，避免「一条样本被多人反复评」在全局平均里占过大权重：

| 指标 | 计算方式 |
|------|----------|
| **人工均分** | 对每个 `sample_id`：对该样本下所有非空 `score` 求算术平均；再对所有 **至少有一条分数** 的样本，将这些 **样本内均分** 再做算术平均。若没有任何带分数的评审，则为空。 |
| **幻觉样本占比** | 分母：**至少有一条人工评审** 的样本数；分子：其中 **至少有一条** `error_type` 为 `hallucination`（不区分大小写）的样本数。 |

报告 JSON 中同时返回 **`human_review_count`**（评审 **条数**）与 **`human_reviewed_sample_count`**（有评审的 **样本数**），`human_review_axis_note` 对上述规则作简短说明。

---

## 3. 前端页面与交互

| 路径 | 说明 |
|------|------|
| `/comparative-eval` | 任务列表；**筛选**（状态 / 数据集 / 名称）、展示 **任务状态**、**双路就绪**；**删除** 二次确认；新建并选数据集时后台灌入，存在 `ingesting` 时 **自动短轮询**；新建可选数据集、远程配置、灌入参数；创建后 **留在列表** |
| `/comparative-eval/:taskId` | 工作台：`ingesting` / `failed` 时顶部 **提示条**；`ingesting` 时 **自动轮询**任务直至就绪；中文筛选、左侧 **序号 + 状态 + 筛选标签**（列表区 **独立滚动**）、右侧详情 **单独纵向滚动**；详情 **分块背景**（输入 / 三列对照 / 裁判）、图片预览与音视频弹窗播放、人工时间线 **序号**；报告 Tab 中 Bad cases 标签 **悬浮提示可点击** 跳转样本 |

API 封装：`frontend/src/api/index.js` 中的 `comparativeEvalApi`、`datasetsApi.mediaUrl`。

组件：`RemoteLlmConfigDialog.vue`、`EvalMediaBlock.vue`（图片 `el-image` 预览、音视频 Dialog）、`EvalModelOutputPanel.vue` 等。

---

## 4. 对比评估 API 一览

前缀：`/api/comparative-eval`（JWT + 权限校验）。

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/meta` | `model:comparative_eval` | 错误类型、`judge_axes`、`task_status_labels` 等常量 |
| GET | `/tasks` | 同上 | 任务列表；查询参数 **`status`**（`ready`/`ingesting`/`failed`）、**`dataset_id`**、**`q`**（名称包含）；返回含 `status`、`status_message`、`dual_output_sample_count`、`mock_pipeline_progress` 等 |
| DELETE | `/tasks/{task_id}` | 同上 | 删除任务及级联数据（依赖表 **ON DELETE CASCADE**） |
| POST | `/tasks` | 同上 | 创建任务；若带 `dataset_id` 则 **`status` 先为 `ingesting`**，灌入与 Mock 推理在 **HTTP 返回后的后台任务** 中执行，响应含 `ingest_queued: true`；无数据集则立即 `ready` 并写空 `eval_summary` |
| POST | `/tasks/{task_id}/ingest-from-dataset` | 同上 | 重新灌入（会清空旧样本与评审） |
| GET | `/tasks/{task_id}` | 同上 | 任务详情 |
| GET | `/tasks/{task_id}/samples` | 同上 | 分页样本；`filter`：all / finetuned_lost / high_error / unreviewed / bad_cases；返回人工与两路 LLM 状态字段 |
| GET | `/tasks/{task_id}/samples/{sample_id}` | 同上 | 单条详情（含 `dataset_id`、多轴 `judgements`） |
| POST | `/tasks/{task_id}/samples/{sample_id}/human-review` | **`model:eval_review`** | 提交人工评审 |
| POST | `/tasks/{task_id}/mock-llm-judge` | `model:comparative_eval` | Mock 裁判（重写样本时 **三轴** 一并生成） |
| POST | `/tasks/{task_id}/refresh-summary` | 同上 | 重算 `eval_summary` |
| GET | `/tasks/{task_id}/report` | 同上 | 报告 JSON；`core_metrics.judge_axis_note` / `human_review_axis_note` 说明裁判与人工聚合范围；人工分与幻觉率为 **样本等权**（见 2.8） |
| GET | `/remote-llm-configs` | 同上 | 列表（密钥脱敏） |
| POST | `/remote-llm-configs` | 同上 | 创建 |
| PUT | `/remote-llm-configs/{id}` | 同上 | 更新 |
| DELETE | `/remote-llm-configs/{id}` | 同上 | 删除 |
| POST | `/remote-llm-configs/{id}/test` | 同上 | 测试 OpenAI 兼容 `chat/completions` |

**数据集媒体**：`GET /api/datasets/{dataset_id}/media/{rel_path}`（`dataset:view`），`rel_path` 为相对上传根目录的安全相对路径。

实现入口：`backend/app/api/comparative_eval.py`、`backend/app/api/datasets.py`。

---

## 5. 权限与配置

- 权限条目：`backend/app/permissions.json`（`model:comparative_eval`、`model:eval_review`）。
- Action 展示名：`backend/app/services/permission_loader.py`。
- 默认角色：`backend/app/services/rbac.py`（研究员含两项；访客仅对比评估查看）。

新增环境执行过一次 `frontend` 的 `npm run collect-permissions` 后，会将路由上的 `meta.permission` 合并进 `backend/app/permissions.discovered.json`。

---

## 6. 与「单模型评估」的关系

| 维度 | 单模型评估 | 对比评估 |
|------|------------|----------|
| 表 | `model_evaluations` | `eval_*` 系列 |
| 对比 | 单模型对参考答案 | 同输入多模型 + 多轴 pairwise + 人工 |
| 数据集 | 使用 `dataset_id` 读文件跑任务 | 使用 `dataset_id` **灌入** `eval_samples`，再在工作台评审 |
| 典型用途 | 训练效果快速报表、回归指标 | 发布前 A/B、与 GT 对齐、人工抽检与 Bad case 追踪 |

两者可并存；后续若需统一入口，可在产品层做「评估类型」分流，底层仍保留两套表以便职责清晰。

---

## 7. 后续接入建议（真实生产）

1. **推理（已接入）**：灌入时若绑定已部署微调模型与远程配置（或平台基线模型），调用真实推理写入 `eval_outputs`；单模型评估对已部署模型调用 Xinference。
2. **裁判**：将 `mock-llm-judge` 替换为调用多模态 Judge API，按 **`axis`** 写入多条 `eval_judgements`（至少保留主轴；微调↔GT 建议独立调用或同一 Prompt 多判）。
3. **指标**：将 `comparative_eval_ingest` 内逐条 `compute_metrics` 替换为 sacreBLEU、rouge-score、CLIP 等库或外部服务。
4. **任务队列**：大数据集时改为异步 Worker（Celery / K8s Job），与单模型评估的扩展思路一致。

---

## 8. 相关文件索引

| 模块 | 路径 |
|------|------|
| 对比评估 API | `backend/app/api/comparative_eval.py` |
| 数据集媒体 | `backend/app/api/datasets.py` |
| 数据集灌入 | `backend/app/services/comparative_eval_ingest.py` |
| Mock 种子与聚合 | `backend/app/services/comparative_eval_service.py` |
| 多模态演示集 | `backend/app/services/seed_multimodal_dataset.py` |
| 单模型评估 API | `backend/app/api/evaluations.py` |
| 单模型评估 Runner | `backend/app/services/evaluation_runner.py` |
| 前端列表 | `frontend/src/views/ComparativeEvalList.vue` |
| 前端工作台 | `frontend/src/views/ComparativeEvalWorkspace.vue` |
