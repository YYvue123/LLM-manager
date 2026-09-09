# 单机正式模型推理调度

## 行为

原页面仅筛选并推荐模型，基础模型始终被标记为未部署；候选在排序前截断，GPU 平均负载不参与模型请求分配。现已接入 Xinference 实时模型清单和数据库共享并发租约，页面能够实际调用模型。

- 按能力、场景、用户数据范围、实际加载状态和节点状态筛选；相同 serving UID 的基础/微调元数据去重。
- least_busy：最少在途请求，使用上次选择时间打破平局；round_robin：最久未被选择者优先；priority：稳定模型 ID 顺序。
- 后端多进程共享并发租约。原模型推理测试、内部推理/评估公共 helper、对外指定模型推理和自动调度均使用相同计数。直接绕过平台调用 Xinference 10003 不会进入平台计数。
- 并发满或熔断时返回 429；无健康授权候选时返回 503；超时返回 504。设置 Retry-After，使用方按需退避，不在 HTTP 服务内无限排队。
- 连接失败、超时、404/408/429/5xx 可切换其他合格候选，最多按配置尝试。请求本身的其他 4xx 不盲目重试。开始向客户端发送原生 SSE 后不再切换模型，错误以 SSE error 返回。
- 连续失败触发冷却熔断；成功清零失败计数。服务异常退出遗留的租约到期后不再占用容量。
- 记录请求 ID、模型 UID、状态和耗时，不在调度记录中保存输入/输出正文。API Key 和内部调用以系统用户 0 记录，受管理员数据范围控制；登录用户调用按自身数据范围可见。

资源部署仍通过已有模型部署/停止部署入口，保留 GPU 租约保护；请求调度不会自动加载/驱逐模型，也不会挤占训练卡。

## 接口

登录页面使用 POST `/api/schedule/chat/completions`，同时要求 `schedule:view` 和 `model:inference`。GET `/api/schedule/schedule` 展示实际状态，GET `/api/schedule/requests` 查询最近尝试。

已有对外接口 POST `/inference/v1/chat/completions` 继续使用推理 API Key，支持 `model=auto` 自动选模。指定模型的非流式请求保留原 payload 转发方式并加入共享限流。自动调度和 stream 请求使用下列受控参数：

```json
{
  "model": "auto",
  "messages": [{"role":"user","content":"请回答我的问题"}],
  "strategy": "least_busy",
  "source": "both",
  "capabilities": [],
  "scenarios": [],
  "use_rules": false,
  "stream": false,
  "temperature": 0,
  "top_p": 1,
  "max_tokens": 256
}
```

支持 system/user/assistant 多轮消息和单张经过校验的图片 data URL。自动调度并非完整 OpenAI API 实现，未开放工具调用、结构化输出等扩展参数。source 可为 base/finetuned/both。指定 model UID 时只调用该授权模型，不能绕过容量限制。

关键词规则只有显式 use_rules=true 时参与。规则标签限定候选池，原 model_chain 列表作为允许的候选集合，不作为顺序执行的多模型工作流。它不是 embedding 语义分类器。

## 流式兼容边界

普通适配器使用原生逐步 SSE 转发，并通过增量到达测试。现有 TinyLLaVA Xinference 原生 stream 分支会挂起，当前仅为该 UID 前缀启用完整生成后的 SSE 兼容输出。响应头 `X-Stream-Mode` 为 native 或 buffered_completion，后者不是 token 实时输出。

`ROUTING_BUFFERED_STREAM_PREFIXES=tinyllava-qwen` 可配置兼容范围；适配器真正修复并验证后可清空。不会将所有模型强制退化为缓冲输出。未升级或重启现有 Xinference 环境以掩盖兼容问题。

## 部署与参数

新增表 routing_states/routing_leases/routing_attempts 由 init_db 创建；当前实现部署于现有单机 SQLite。生产数据库备份：`/data/HxProject/training/platform/maintenance/routing-20260908-220619/platform.db`。

所有配置已加入 backend/.env.example：

| 配置 | 默认 |
|---|---:|
| ROUTING_MAX_INFLIGHT_PER_MODEL | 4 |
| ROUTING_REQUEST_TIMEOUT_SECONDS | 180 |
| ROUTING_ATTEMPT_TIMEOUT_SECONDS | 60 |
| ROUTING_MAX_ATTEMPTS | 3 |
| ROUTING_FAILURE_THRESHOLD | 3 |
| ROUTING_CIRCUIT_SECONDS | 30 |
| ROUTING_LOG_RETENTION_DAYS | 7 |

lease 的有效期覆盖总超时加清理余量；旧记录在新请求准入时清理。日志平均耗时使用指数移动平均，仅代表平台观测值。

服务更新后重启 llm-backend；前端 npm run build 自动执行 collect-permissions。沿用已有权限码，不新增绕过授权的入口。当前是单机请求路由/准入实现，不包含 Kubernetes 自动扩缩容、多机分布式调度或按成本计费。

## 验收

全部 30 项后端测试通过，覆盖并发竞争、租约过期、熔断、权限隔离、UID 去重、故障切换、原生增量 SSE、TinyLLaVA SSE 兼容、直接推理共享限流，以及原有训练/评估回归。前端构建通过，保留已有大 bundle 提示。

真实模型验收：调度图像推理得到 red；TinyLLaVA SSE 兼容成功；两个实际 serving UID 连续四次轮询为 A/B/A/B；API Key 的自动和指定模型调用通过；错误 Key 返回 401；并发计数归零。临时模型已撤销，原有 baseline 推理部署保留。机器可读结果见 `model-scheduling-acceptance.json`。
