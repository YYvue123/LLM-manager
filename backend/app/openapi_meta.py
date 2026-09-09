"""OpenAPI / Swagger 文档元数据，突出模型调用公共 API。"""

API_DESCRIPTION = """
企业内部 LLM 微调平台 REST API。

## 认证方式

平台管理接口（`/api/*`，登录/注册除外）使用登录 JWT：

`Authorization: Bearer <access_token>`

模型调用**公共 API**（`/inference/v1/*`）使用独立的推理密钥，**不是**网页登录 Token：

`Authorization: Bearer <个人推理 API Key 或 INFERENCE_API_KEY>`

每位登录用户可在「个人中心」生成自己的推理 Key；调用记录会对应到该用户。环境变量 `INFERENCE_API_KEY` 仍可作为平台共享 Key（记录显示为公共 API）。请只保存在可信服务端。

## 模型调用公共 API（重点）

兼容 OpenAI Chat Completions，站点根路径下的地址为：

- `GET /inference/v1/models`：列出当前已部署、可由平台管理的模型 UID
- `POST /inference/v1/chat/completions`：对话推理

指定模型时，`model` 填写已部署模型的 serving UID；平台会注入该模型绑定的提示词模板后再转发推理后端。

`model` 为 `auto`（或请求 `stream=true`）时走平台调度：按实时负载选择已加载模型，不会自动部署模型。可选字段：

- `strategy`：`least_busy`（最少并发）、`round_robin`（轮询）、`priority`（固定顺序）
- `capabilities` / `scenarios`：能力、场景 code 数组，缩小候选范围
- `use_rules`：是否启用关键词规则限定候选池

常见状态码：`401` Key 无效，`429` 并发已满，`503` 无可用模型或上游不可用，`504` 超时。`stream=true` 为 SSE；部分 TinyLLaVA 模型会在完整生成后再返回。

Swagger 中请使用 **InferenceApiKey**（或 HTTP Bearer）填入推理 Key 后再调试「公网推理」分组；调试 `/api/*` 时填入登录 JWT。
"""

OPENAPI_TAGS = [
    {
        "name": "公网推理",
        "description": (
            "OpenAI 兼容的模型调用公共入口，使用个人推理 API Key 或 `INFERENCE_API_KEY`。"
            "指定 serving UID 直连已部署模型；`model=auto` 走平台调度。"
        ),
    },
    {"name": "认证", "description": "登录与注册，无需 JWT。"},
    {"name": "仪表盘", "description": "工作台统计。"},
    {"name": "数据集", "description": "训练/评估数据集。"},
    {"name": "任务", "description": "微调训练任务。"},
    {"name": "基础模型", "description": "预训练/基础模型资产。"},
    {"name": "用户管理", "description": "平台用户。"},
    {"name": "微调模型", "description": "训练产物、部署与推理测试。"},
    {"name": "通知管理", "description": "站内通知。"},
    {"name": "角色管理", "description": "角色与权限。"},
    {"name": "系统监控", "description": "主机与 GPU 监控。"},
    {"name": "操作审计", "description": "关键操作记录。"},
    {"name": "实验分组", "description": "实验对比。"},
    {"name": "任务模板", "description": "训练任务模板。"},
    {"name": "模型评估", "description": "自动化评估。"},
    {"name": "对比评估", "description": "人工对比评估。"},
    {"name": "能力分类", "description": "调度用能力标签。"},
    {"name": "提示词模板", "description": "推理系统提示词。"},
    {"name": "业务场景", "description": "调度用业务场景。"},
    {"name": "模型调度", "description": "登录态统一推理与调度（JWT）。"},
    {"name": "语义路由", "description": "语义路由规则。"},
    {"name": "算力节点", "description": "训练/推理节点。"},
]
