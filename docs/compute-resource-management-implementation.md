# 算力资源统一管理与调度 — 实施方案

本文档对应《功能差距分析》2.1 节，给出**可落地的分阶段实施方案**，便于按优先级迭代。

---

## 一、目标与现状简述

| 需求 | 现状 | 缺失 |
|------|------|------|
| 算力按需分配、多模型训练/推理稳定运行 | 任务仅 `gpu_count`，无节点概念；监控有真实 GPU 但未与调度绑定；仪表盘 GPU 为 Mock | 算力池/节点管理、资源调度器、仪表盘与 nvidia-smi 打通、异构算力（昇腾） |

---

## 二、分阶段实施

### Phase 1：仪表盘 GPU 与真实 nvidia-smi 打通（快速见效）

**目标**：仪表盘 GPU 使用率展示真实数据，无 GPU 时友好提示。

**后端**：

- 复用系统监控已有的 `_get_gpu_info()`（nvidia-smi 查询）。
- 将 `/api/dashboard/gpu-usage` 改为返回统一结构：
  - `{ "available": bool, "gpus": [ { "index", "name", "utilization_percent", "memory_used_mb", "memory_total_mb" }, ... ] }`
  - 无 GPU 或失败时：`available: false`, `gpus: []`。

**前端**：

- 调用 `getGpuUsage()` 后根据 `available` 与 `gpus.length` 渲染：
  - 有数据：按 `gpus` 列表展示每张卡的名称与使用率（可加显存条）。
  - 无数据：展示「暂无 GPU 数据（需 nvidia-smi）」，不再使用 Mock 随机数。

**验收**：在有 NVIDIA 驱动的机器上仪表盘显示真实使用率；无 GPU 时显示“暂无 GPU 数据”。

---

### Phase 2：算力池/节点管理

**目标**：支持注册 GPU/昇腾节点、标签、可用性、容量，为后续调度提供数据基础。

**数据模型**（新建表 `compute_nodes`）：

- `id`, `name`, `host`, `port`（可选，用于 agent 上报）
- `vendor`: `nvidia` | `ascend`（后续可扩展）
- `gpu_count` 或 `device_count`：卡数
- `labels`: JSON 数组，如 `["A100", "train"]`，用于调度筛选
- `status`: `online` | `offline` | `maintenance`
- `capacity`: JSON，如 `{"vram_per_device_gb": 40, "total_devices": 4}`
- `last_heartbeat_at`：最近一次上报时间，用于判定在线
- `created_at`, `updated_at`

**API**（新建 `/api/compute-nodes`）：

- `GET /`：列表（支持按 status、vendor、labels 筛选）
- `POST /`：注册节点（需权限如 `compute_node:create`）
- `GET /{id}`：详情
- `PATCH /{id}`：更新（标签、status、capacity）
- `DELETE /{id}`：删除（需权限）

**前端**：

- 新增「算力节点」菜单与列表页：表格展示节点名、host、vendor、卡数、状态、标签、最近心跳。
- 支持新增/编辑/删除节点（表单：name、host、vendor、卡数、标签、status）。

**权限**：按 `.cursor/rules/permission-workflow.mdc` 在 `permissions.json`、`permission_loader.py`、`rbac.py` 中增加 `compute_node:create`、`compute_node:update`、`compute_node:delete`、`compute_node:view`，路由与按钮按权限控制。

---

### Phase 3：任务与调度绑定

**目标**：任务/推理请求与具体节点（或节点组）绑定，具备简单排队与分配策略。

**任务模型扩展**（表 `tasks`）：

- `assigned_node_id: int | null`：分配到的算力节点（已实现）。
- `assigned_gpu_indexes: text`（JSON 数组，如 `[0, 1]`）：节点内具体 GPU 索引；空数组表示由节点内部调度（已实现）。
- 多节点训练可后续扩展为 `assigned_node_ids`。

**调度器逻辑**（位于 `app/services/compute_scheduler.py`）：

- **分配**：创建任务时根据 `gpu_count`、`labels`（与节点标签匹配）、节点 `status=online` 与当前负载，选择满足条件的节点并写入 `assigned_node_id`。
- **GPU 级绑定**：API 层 `POST /api/tasks` 接收 `assigned_gpu_indexes`，校验越界、与 `gpu_count` 一致，写入任务表；列表/详情通过 `assigned_gpu_indexes` 展示具体占用的 GPU。
- **策略**：优先选负载低的节点；若无可用节点则任务保持 `pending`，并可选写入"排队原因"（如"无满足 4×A100 的在线节点"）。
- **心跳与状态**：节点离线时，其上的 `running` 任务可标记为 `failed` 或 `interrupted`，并释放占用。

**推理侧**（已实现 GPU 级绑定）：

- `FinetunedModel` 新增 `deployed_gpu_indexes`；`POST /api/models/{id}/deploy` 可同时接收 `node_id` 与 `gpu_indexes`，校验后写入；`undeploy` 时清空。
- 部署时可选择"运行在哪些节点上 + 占用哪些 GPU"，与节点绑定；调度器在分配推理实例时同样按节点容量与标签匹配。

**前端**（已实现）：

- 任务创建表单：选择算力节点后调用 `GET /api/compute-nodes/{id}/gpu-usage` 获取 GPU 占用，支持复选选具体 GPU（已占用项禁用、超出 `gpu_count` 禁用）；不选则由调度器自动分配。
- 任务详情/列表展示「分配节点」与「分配 GPU」（GPU0、GPU1 等标签）。
- 微调模型部署弹窗复用同一 GPU 多选交互；列表/详情新增「占用资源 (GPU)」列。
- 算力节点列表/详情展示 `gpu_used / gpu_total`、每张 GPU 的占用情况、当前任务与绑定模型。

---

### Phase 4：异构算力接入（华为昇腾）

**目标**：支持非 NVIDIA 资源接入与调度。

**抽象**：

- 定义「算力采集接口」：按节点返回设备列表及每设备的 utilization、memory_used/total 等（与现有 nvidia-smi 结构对齐）。
- NVIDIA：继续用 nvidia-smi（本机或通过 agent 上报）。
- 昇腾：在 `app/services/ascend_info.py` 中实现采集（如调用 npu-smi 或厂商 API），返回与 NVIDIA 同构的 `gpus` 列表（字段可统一为 `device_index`, `name`, `utilization_percent`, `memory_used_mb`, `memory_total_mb`）。

**节点类型**：

- `compute_nodes.vendor = ascend` 的节点，心跳或上报时带上昇腾采集结果；调度器按 `vendor` 选择对应采集逻辑，或由节点上报统一格式的 JSON。

**调度与展示**：

- 仪表盘/系统监控可按节点或按 vendor 聚合展示“NVIDIA 总使用率”“昇腾总使用率”。
- 任务/推理在指定 `hardware_type=ascend` 时，仅从 `vendor=ascend` 的节点中分配。

---

## 三、建议实施顺序

1. **Phase 1**：仪表盘 GPU 与 nvidia-smi 打通（本文档配套代码已实现）。
2. **Phase 2**：算力池/节点管理（表 + API + 前端 CRUD + 权限）。
3. **Phase 3**：任务与调度绑定（`assigned_node_id` + 调度器 + 前端展示）。
4. **Phase 4**：异构算力（昇腾采集 + vendor 分支 + 调度与展示）。

---

## 四、与差距分析其他章节的关系

- **2.2 环境适配**：算力节点可记录 OS/驱动版本，便于做适配矩阵。
- **4.1 真实训练与多硬件**：任务绑定到节点后，训练执行器可根据节点 vendor 选择 NVIDIA 或昇腾 执行路径。
- **5.1/5.3 推理与网关**：部署与实例与节点绑定后，网关可将请求路由到具体节点上的推理实例，并做负载均衡与自愈。

按上述顺序实施，可逐步补齐「算力资源统一管理与调度」的缺口，并与现有任务、监控、部署能力对齐。

---

## 五、推理部署与网关（5.1/5.3 骨架）

在**未接入真实 XInference/vLLM** 的前提下，可以先把「部署与节点绑定 + 网关路由 + 负载均衡 + 自愈」的**数据与流程**做出来，等有真实推理服务后只改“转发”实现即可。

### 5.5.1 部署与实例与节点绑定

| 项 | 做法 |
|----|------|
| **数据** | `FinetunedModel` 增加 `deployed_node_id`、`deployed_gpu_indexes`（JSON 数组）。部署时可选节点与具体 GPU，写入这两个字段；`endpoint` 可按节点生成（如 `http://{node.host}:8000/v1/models/...`），当前仍可为占位 URL。 |
| **推理回显** | `POST /models/{id}/chat` 自动持久化最近一次 `last_inference_prompt` / `last_inference_result` / `last_inference_at` 到 `FinetunedModel`，便于在列表与详情展示「推理测试结果」。 |
| **扩展（一模型多实例）** | 可选新建表 `deployment_instances`（model_id, node_id, endpoint, status），部署时创建一条实例；同一模型可部署到多节点，便于后面做负载均衡。 |

### 5.5.2 统一推理网关

| 项 | 做法 |
|----|------|
| **入口** | 保留现有 `POST /api/models/{id}/chat`，或新增 `POST /api/inference/chat`（body 含 model_id / prompt）。网关逻辑：根据 model_id 查已部署实例（当前即该 model 的 deployed_node_id / endpoint，或从 deployment_instances 查）。 |
| **路由** | 只从「节点在线」的实例中选一个（过滤 `node.status == 'online'`）；若无可用实例则返回 503 或提示未部署。 |
| **转发** | 当前仍调用现有 Mock 响应；后续将“转发”改为请求真实 endpoint（如 OpenAI 兼容接口）即可。响应中可带 `routed_node_id` / `routed_endpoint` 便于调试。 |

### 5.5.3 负载均衡

| 项 | 做法 |
|----|------|
| **策略** | 当同一模型有多条实例（多节点）时，网关在可用实例中轮询或随机选一个；也可按节点负载（如 GPU 使用率）选最闲节点。 |
| **实现** | 依赖「一模型多实例」数据（如 deployment_instances）；若暂未建表，可先做单实例路由，逻辑预留“多实例选择”接口。 |

### 5.5.4 自愈

| 项 | 做法 |
|----|------|
| **选实例时** | 只选 `node.status == 'online'` 的实例；节点离线/维护时自动不选，实现简单“自愈”（不往坏节点打流量）。 |
| **可选** | 实例表增加 `status`（healthy/unhealthy），定时对 endpoint 做 HTTP 健康检查，失败则标 unhealthy，网关只选 healthy 实例；或结合现有节点心跳扩展。 |

### 5.5.5 实施顺序建议

1. **先做**：`FinetunedModel.deployed_node_id` + 部署 API 支持选节点；`/models/{id}/chat` 内部按 model 查节点、仅当节点在线时“路由”（当前仍 Mock），并在响应中带 `routed_node_id`。
2. **再做**：如需一模型多实例，则加 `deployment_instances` 表与部署时写实例；网关从实例列表按节点在线 + 轮询/随机选实例，再转发（仍 Mock）。
3. **后续**：接入真实推理服务时，仅把“转发”从 Mock 改为 HTTP 调用真实 endpoint；负载均衡与自愈逻辑可复用。
