# 对外 API 文档与 CI/CD 集成

本文档描述 LLM 微调平台对外暴露的 REST API 及在 CI/CD 中的使用方式。除登录/注册外，所有接口均需在请求头中携带 JWT。

---

## 一、概述

### 1.1 Base URL 与规范

- **Base URL**：部署后为 `https://<your-host>/api`，本地开发一般为 `http://localhost:8000/api`。
- **Content-Type**：请求体使用 `application/json`；文件上传使用 `multipart/form-data`。
- **认证方式**：`Authorization: Bearer <access_token>`（登录接口返回的 `access_token`）。

### 1.2 认证接口（无需 Token）

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/auth/login` | 登录，返回 JWT |
| POST | `/api/auth/register` | 注册新用户 |

**登录请求与响应示例**

```json
// POST /api/auth/login
{"username": "your_username", "password": "your_password"}

// 200 响应
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "username": "your_username",
  "role": "researcher"
}
```

后续所有请求在 Header 中增加：`Authorization: Bearer <access_token>`。

---

## 二、各模块接口清单

以下接口均需在 Header 中携带有效 JWT；部分接口还需对应 RBAC 权限（见平台权限配置）。

### 2.1 认证 / 用户

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/auth/login` | 登录 |
| POST | `/api/auth/register` | 注册 |
| GET | `/api/users/me` | 当前用户信息 |
| PUT | `/api/users/me` | 更新当前用户 |
| GET | `/api/users` | 用户列表（分页、筛选） |
| GET | `/api/users/options` | 用户下拉选项 |
| GET | `/api/users/{user_id}` | 用户详情 |
| POST | `/api/users` | 创建用户（需权限） |
| PUT | `/api/users/{user_id}` | 更新用户 |
| DELETE | `/api/users/{user_id}` | 删除用户 |

---

### 2.2 角色与权限

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/roles` | 角色列表 |
| GET | `/api/roles/permissions` | 全部权限列表（树形） |
| GET | `/api/roles/{role_id}` | 角色详情（含权限） |
| PUT | `/api/roles/{role_id}` | 更新角色及其权限 |

---

### 2.3 数据集

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/datasets` | 列表（分页、search/version/样本数/时间范围/排序） |
| GET | `/api/datasets/{id}` | 详情 |
| GET | `/api/datasets/{id}/preview` | 数据预览 |
| POST | `/api/datasets/upload` | 上传数据集（multipart/form-data：file + name + description） |
| GET | `/api/datasets/{id}/download` | 下载文件 |
| POST | `/api/datasets/batch-delete` | 批量删除（body: `{"ids": [1,2,3]}`） |
| DELETE | `/api/datasets/{id}` | 删除单条 |

**列表常用查询参数**：`page`, `page_size`, `search`, `version`, `sample_count_min`, `sample_count_max`, `created_at_start`, `created_at_end`, `sort_by`, `sort_order`。

---

### 2.4 基础模型

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/base_models` | 列表（分页、筛选、排序） |
| GET | `/api/base_models/options` | 下拉选项（创建任务时选训练源） |
| GET | `/api/base_models/{id}` | 详情 |
| POST | `/api/base_models` | 新增 |
| PUT | `/api/base_models/{id}` | 更新 |
| DELETE | `/api/base_models/{id}` | 删除 |

---

### 2.5 训练任务（核心，CI/CD 常用）

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/tasks/training-params-spec` | 训练参数规格与预设（前端表单用） |
| GET | `/api/tasks/estimate` | 显存/时间预估（query: base_model_id 或 parent_model_id + dataset_id + gpu_count 等） |
| GET | `/api/tasks` | 任务列表（分页、状态/实验/数据集/GPU/时间/排序） |
| GET | `/api/tasks/{id}` | 任务详情（含 loss 曲线、日志、训练参数） |
| GET | `/api/tasks/{id}/checkpoints` | 该任务的 checkpoint 列表 |
| GET | `/api/tasks/{id}/checkpoint/{step}/download` | 下载指定步数 checkpoint（zip） |
| POST | `/api/tasks` | **创建任务** |
| POST | `/api/tasks/{id}/stop` | 停止任务 |
| POST | `/api/tasks/{id}/retry` | 重试失败任务 |
| DELETE | `/api/tasks/{id}` | 删除任务 |

**创建任务请求体（POST /api/tasks）**

```json
{
  "name": "my-finetune-run",
  "source_type": "base",
  "source_id": 1,
  "dataset_id": 1,
  "val_dataset_id": null,
  "gpu_count": 2,
  "training_config": {},
  "experiment_id": null,
  "assigned_node_id": 1,
  "assigned_gpu_indexes": [0, 1]
}
```

- `source_type`：`"base"`（基础模型）或 `"finetuned"`（微调模型，继续微调）。
- `source_id`：对应基础模型 ID 或微调模型 ID。
- `training_config`：可选，不传则使用默认训练参数；可参考 `GET /api/tasks/training-params-spec` 的 `defaults` 与 `presets`。
- `experiment_id`：可选，实验分组 ID。
- `assigned_node_id`：可选，指定算力节点；不传则自动调度。
- `assigned_gpu_indexes`：可选，节点内具体 GPU 索引数组。传值时必须同时传 `assigned_node_id`，且长度需等于 `gpu_count`；不传则由节点内部调度。

**创建任务响应示例**：`{"id": 123, "name": "my-finetune-run", "status": "pending", "assigned_node_id": 1, "assigned_node_name": "node-1", "assigned_gpu_indexes": [0, 1]}`

任务列表/详情新增字段：`assigned_gpu_indexes`（数组，未指定 GPU 时为 `[]`）。

**列表常用查询参数**：`page`, `page_size`, `status`, `search`, `gpu_count`, `experiment_id`, `dataset_id`, `created_by`, `created_at_start`, `created_at_end`, `sort_by`, `sort_order`。

---

### 2.6 微调模型

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/models` | 列表（分页、部署状态/创建人/时间/排序） |
| GET | `/api/models/options` | 下拉选项（继续微调、评估目标等） |
| GET | `/api/models/{id}` | 详情（lineage、训练参数、MLflow 指标等） |
| GET | `/api/models/{id}/files` | 模型文件列表 |
| GET | `/api/models/{id}/download` | 下载指定文件（query: `file=adapter_model.safetensors` 等） |
| PATCH | `/api/models/{id}/metadata` | 更新元数据（能力/场景标签、显存、`prompt_template_id` 等） |
| POST | `/api/models/{id}/chat` | 在线推理（body: `prompt`；当前 Mock）。**自动持久化最近一次 prompt/result/时间**，列表与详情会回显 |
| POST | `/api/models/{id}/deploy` | 一键部署（body 可选 `node_id`、`gpu_indexes`、`prompt_template_id`） |
| POST | `/api/models/{id}/undeploy` | 停止部署（同时清空 `deployed_node_id` 与 `deployed_gpu_indexes`） |
| GET | `/api/models/{id}/evaluations` | 该模型下的评估记录列表 |
| DELETE | `/api/models/{id}` | 删除 |

**列表常用查询参数**：`page`, `page_size`, `search`, `deployed`, `created_by`, `created_at_start`, `created_at_end`, `sort_by`, `sort_order`。

**部署请求体（POST /api/models/{id}/deploy）**

```json
{ "node_id": 1, "gpu_indexes": [0, 1], "prompt_template_id": 3 }
```

- `node_id`：可选，指定算力节点；不传时由网关按可用节点路由。
- `gpu_indexes`：可选，节点内具体 GPU 索引数组；必须同时传 `node_id`，超出节点 `device_count` 将返回 400。
- `prompt_template_id`：可选，部署时绑定的提示词模板。

**响应**：`{ "endpoint": "...", "deployed_node_id": 1, "deployed_gpu_indexes": [0, 1] }`。

**列表/详情新增字段**：`endpoint`、`task_id` + `task_name`（来源训练任务）、`deployed_node_id` + `deployed_node_name`、`deployed_gpu_indexes`、`last_inference_at`、`last_inference_prompt`、`last_inference_result`。

---

### 2.7 实验分组与任务模板

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/experiments` | 实验分组列表 |
| GET | `/api/experiments/options` | 实验下拉选项 |
| GET | `/api/experiments/{id}` | 实验详情 |
| GET | `/api/experiments/{id}/tasks` | 该实验下的任务（Runs） |
| POST | `/api/experiments` | 新建实验 |
| PUT | `/api/experiments/{id}` | 更新实验 |
| DELETE | `/api/experiments/{id}` | 删除实验 |
| GET | `/api/task-templates` | 任务模板列表 |
| GET | `/api/task-templates/options` | 模板下拉选项 |
| GET | `/api/task-templates/{id}` | 模板详情 |
| POST | `/api/task-templates` | 新建模板（body 含 name、task_id 等） |
| PUT | `/api/task-templates/{id}` | 更新模板 |
| DELETE | `/api/task-templates/{id}` | 删除模板 |

---

### 2.8 模型评估

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/evaluations` | 发起评估（目标：微调模型或任务 Checkpoint） |
| GET | `/api/evaluations` | 评估列表（分页、状态/模型/任务筛选） |
| GET | `/api/evaluations/{id}` | 评估详情与报告 |
| POST | `/api/evaluations/{id}/stop` | 停止运行中的评估 |

**发起评估请求体（POST /api/evaluations）**：`target_type`（`"model"` \| `"checkpoint"`）、`model_id`（target_type=model 时必填）、`task_id` 与 `checkpoint_step`（target_type=checkpoint 时必填）、`dataset_id`（评估集）、可选 `name`、`eval_config`（评估参数对象）。

---

### 2.9 仪表盘与系统监控

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/dashboard/stats` | 仪表盘统计（用户/任务/数据集/模型数等） |
| GET | `/api/dashboard/task-trend` | 近 7 天任务趋势 |
| GET | `/api/dashboard/gpu-usage` | GPU 使用率（nvidia-smi） |
| GET | `/api/system/stats` | 系统监控汇总（CPU/内存/磁盘/网络/GPU） |

---

### 2.10 提示词模板

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/prompt-templates/meta` | 分类与模型族元数据 |
| GET | `/api/prompt-templates` | 列表（search/category/is_active/排序） |
| GET | `/api/prompt-templates/options` | 下拉选项（`active_only` 默认 true） |
| GET | `/api/prompt-templates/{id}` | 详情 |
| POST | `/api/prompt-templates` | 新建（body: code、name、category、system_prompt 等） |
| PUT | `/api/prompt-templates/{id}` | 更新 |
| DELETE | `/api/prompt-templates/{id}` | 删除（被微调模型引用时拒绝） |
| POST | `/api/prompt-templates/{id}/preview` | 预览 System 提示词 |

权限：`prompt_template:list|view|create|edit|delete`。模板仅含 **System 提示词**；用户消息由推理调用方在运行时传入。

---

### 2.11 能力分类、业务场景、模型调度、算力节点

| 方法 | 路径 | 说明 |
|------|------|------|
| GET/POST/PUT/DELETE | `/api/capabilities` | 能力分类 CRUD |
| GET | `/api/capabilities/options` | 能力下拉选项 |
| GET/POST/PUT/DELETE | `/api/scenarios` | 业务场景 CRUD |
| GET | `/api/scenarios/options` | 场景下拉选项 |
| GET | `/api/schedule/candidates` | 调度候选模型 |
| GET | `/api/schedule/schedule` | 调度结果 |
| GET | `/api/schedule/gpu-load` | GPU 负载 |
| GET/POST/PATCH/DELETE | `/api/compute-nodes` | 算力节点 CRUD；列表/详情返回 `gpu_total`、`gpu_used`、`gpu_used_indexes`、`active_task_count`、`deployed_model_count`、`active_tasks`、`deployed_models` |
| GET | `/api/compute-nodes/options` | 节点下拉选项（含 `gpu_used`、`gpu_used_indexes`，供前端选具体 GPU） |
| GET | `/api/compute-nodes/{id}` | 节点详情，额外返回 `gpus: [{index, in_use, assignments}]` |
| GET | `/api/compute-nodes/{id}/stats` | 节点设备实时状态（nvidia-smi / npu-smi，无硬件时 Mock） |
| GET | `/api/compute-nodes/{id}/gpu-usage` | 节点每张 GPU 的占用聚合：`{ device_count, gpu_used_indexes, gpus, active_tasks, deployed_models }`；前端"选具体 GPU"使用 |

---

### 2.12 语义路由

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/semantic-route/route` | 语义路由（body 含输入文本等） |
| GET | `/api/semantic-route/route` | 同上（GET 版） |
| GET | `/api/semantic-route/rules` | 路由规则列表 |
| POST | `/api/semantic-route/rules` | 新建规则 |
| PUT | `/api/semantic-route/rules/{id}` | 更新规则 |
| DELETE | `/api/semantic-route/rules/{id}` | 删除规则 |

---

### 2.13 通知与审计

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/notifications/mine` | 当前用户通知列表 |
| GET | `/api/notifications/mine/unread-count` | 未读数量 |
| POST | `/api/notifications/mine/{id}/read` | 标为已读 |
| POST | `/api/notifications/mine/read-all` | 全部已读 |
| GET | `/api/audit` | 操作审计日志（按资源类型/操作/时间等筛选） |

---

## 三、CI/CD 集成示例

### 3.1 环境变量约定

脚本中建议使用环境变量配置 Base URL 与账号，便于在不同环境中切换：

```bash
export API_BASE="http://localhost:8000/api"
export API_USER="your_ci_username"
export API_PASS="your_ci_password"
```

### 3.2 获取 Token（Shell + curl）

```bash
#!/bin/bash
RESP=$(curl -s -X POST "${API_BASE}/auth/login" \
  -H "Content-Type: application/json" \
  -d "{\"username\":\"${API_USER}\",\"password\":\"${API_PASS}\"}")
TOKEN=$(echo "$RESP" | jq -r '.access_token')
if [ "$TOKEN" = "null" ] || [ -z "$TOKEN" ]; then
  echo "Login failed: $RESP"
  exit 1
fi
echo "Token obtained."
```

### 3.3 创建训练任务并轮询至完成（Shell）

```bash
#!/bin/bash
# 假设 TOKEN 已通过 3.2 获取
BASE="${API_BASE}"
AUTH="Authorization: Bearer $TOKEN"

# 1) 创建任务
CREATE_RESP=$(curl -s -X POST "$BASE/tasks" \
  -H "Content-Type: application/json" \
  -H "$AUTH" \
  -d '{
    "name": "ci-finetune-'$(date +%Y%m%d-%H%M%S)'",
    "source_type": "base",
    "source_id": 1,
    "dataset_id": 1,
    "gpu_count": 1
  }')
TASK_ID=$(echo "$CREATE_RESP" | jq -r '.id')
if [ "$TASK_ID" = "null" ] || [ -z "$TASK_ID" ]; then
  echo "Create task failed: $CREATE_RESP"
  exit 1
fi
echo "Task created: id=$TASK_ID"

# 2) 轮询状态直至 completed / failed
while true; do
  STATUS_RESP=$(curl -s -H "$AUTH" "$BASE/tasks/$TASK_ID")
  STATUS=$(echo "$STATUS_RESP" | jq -r '.status')
  PROGRESS=$(echo "$STATUS_RESP" | jq -r '.progress')
  echo "Task $TASK_ID status=$STATUS progress=$PROGRESS"
  case "$STATUS" in
    completed)
      CREATED_MODEL=$(echo "$STATUS_RESP" | jq -r '.created_model_id')
      echo "SUCCESS. created_model_id=$CREATED_MODEL"
      exit 0
      ;;
    failed)
      echo "FAILED: $STATUS_RESP"
      exit 1
      ;;
  esac
  sleep 15
done
```

### 3.4 查询任务列表并筛选（curl）

```bash
# 查询最近 10 条“运行中”任务
curl -s -H "Authorization: Bearer $TOKEN" \
  "${API_BASE}/tasks?page=1&page_size=10&status=running"

# 按实验分组筛选
curl -s -H "Authorization: Bearer $TOKEN" \
  "${API_BASE}/tasks?experiment_id=1&page=1&page_size=20"
```

### 3.5 获取微调模型列表并触发部署（Shell）

```bash
# 列出已完成的微调模型（第一页）
curl -s -H "Authorization: Bearer $TOKEN" \
  "${API_BASE}/models?page=1&page_size=10"

# 对指定模型发起部署（可选 node_id、gpu_indexes、prompt_template_id）
curl -s -X POST -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  "${API_BASE}/models/1/deploy" \
  -d '{"node_id":1,"gpu_indexes":[0,1]}'
```

### 3.6 发起模型评估并轮询结果（Shell）

```bash
# 在微调模型上发起评估（需 model:evaluate 权限）
EVAL_RESP=$(curl -s -X POST "$BASE/evaluations" \
  -H "Content-Type: application/json" \
  -H "$AUTH" \
  -d '{
    "target_type": "model",
    "model_id": 1,
    "dataset_id": 2,
    "eval_config": {}
  }')
EVAL_ID=$(echo "$EVAL_RESP" | jq -r '.id')
echo "Evaluation created: id=$EVAL_ID"

# 轮询评估状态
while true; do
  EVAL_STATUS=$(curl -s -H "$AUTH" "$BASE/evaluations/$EVAL_ID" | jq -r '.status')
  echo "Evaluation status: $EVAL_STATUS"
  [ "$EVAL_STATUS" = "completed" ] || [ "$EVAL_STATUS" = "failed" ] && break
  sleep 5
done
```

### 3.7 Python 示例：登录 + 创建任务 + 轮询

```python
import os
import time
import requests

API_BASE = os.environ.get("API_BASE", "http://localhost:8000/api")
API_USER = os.environ.get("API_USER", "your_ci_username")
API_PASS = os.environ.get("API_PASS", "your_ci_password")

def login():
    r = requests.post(
        f"{API_BASE}/auth/login",
        json={"username": API_USER, "password": API_PASS},
    )
    r.raise_for_status()
    return r.json()["access_token"]

def create_task(token, name, source_type, source_id, dataset_id, gpu_count=1, **kwargs):
    headers = {"Authorization": f"Bearer {token}"}
    body = {
        "name": name,
        "source_type": source_type,
        "source_id": source_id,
        "dataset_id": dataset_id,
        "gpu_count": gpu_count,
        **kwargs,
    }
    r = requests.post(f"{API_BASE}/tasks", json=body, headers=headers)
    r.raise_for_status()
    return r.json()

def get_task(token, task_id):
    r = requests.get(f"{API_BASE}/tasks/{task_id}", headers={"Authorization": f"Bearer {token}"})
    r.raise_for_status()
    return r.json()

def wait_task_complete(token, task_id, poll_interval=15, timeout=3600):
    start = time.time()
    while time.time() - start < timeout:
        t = get_task(token, task_id)
        status = t.get("status")
        progress = t.get("progress", 0)
        print(f"Task {task_id}: status={status}, progress={progress}")
        if status == "completed":
            return t
        if status == "failed":
            raise RuntimeError(f"Task failed: {t.get('error_message', t)}")
        time.sleep(poll_interval)
    raise TimeoutError(f"Task {task_id} did not complete within {timeout}s")

if __name__ == "__main__":
    token = login()
    created = create_task(
        token,
        name=f"ci-python-{int(time.time())}",
        source_type="base",
        source_id=1,
        dataset_id=1,
    )
    task_id = created["id"]
    print(f"Created task id={task_id}")
    result = wait_task_complete(token, task_id)
    print(f"Done. created_model_id={result.get('created_model_id')}")
```

### 3.8 Python：获取仪表盘统计与系统监控

```python
def get_dashboard_stats(token):
    r = requests.get(
        f"{API_BASE}/dashboard/stats",
        headers={"Authorization": f"Bearer {token}"},
    )
    r.raise_for_status()
    return r.json()  # total_tasks, running_tasks, total_models, etc.

def get_system_stats(token):
    r = requests.get(
        f"{API_BASE}/system/stats",
        headers={"Authorization": f"Bearer {token}"},
    )
    r.raise_for_status()
    return r.json()  # CPU, memory, disk, GPU
```

---

## 四、错误处理与权限

- **401**：未提供 Token 或 Token 无效/过期 → 重新调用 `/api/auth/login` 获取新 Token。
- **403**：无对应操作权限 → 检查当前用户角色与权限配置（如 `task:create`、`model:list` 等）。
- **404**：资源不存在（如错误的 task_id、model_id）。
- **422**：请求体验证失败（字段缺失或类型错误），响应体中有 `detail` 列表说明。

CI/CD 中建议对非 2xx 响应做重试（如 5xx）或直接失败并记录日志，便于排查。

---

## 五、OpenAPI 文档

部署后可通过浏览器访问自动生成的交互式文档（若未在 FastAPI 中关闭）：

- **平台页面**：`http://<host>/api-docs`（登录后，含公共推理说明 + Swagger）
- **Swagger UI**：`http://<host>/docs`（Nginx 转发到后端；直连后端则为 `http://<host>:8000/docs`）
- **ReDoc**：`http://<host>/redoc`
- **OpenAPI JSON**：`http://<host>/openapi.json` 或 `http://<host>/api/openapi.json`

模型调用公共 API 使用 `INFERENCE_API_KEY`（Swagger 中为 **InferenceApiKey**），与 `/api/*` 的登录 JWT 分开。
