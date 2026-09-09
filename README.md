# LLM 微调平台

企业内部 **数据集 → TinyLLaVA 真实训练 → 导出部署 → OpenAI 兼容推理** 的管理控制台。训练在独立 worker 中跑，不占用 FastAPI 进程；已部署模型走本机 Xinference/vLLM。GPU 占用与推理部署共用租约。

默认安装目录 `/opt/llm-manager`，运行用户 `llm`。GPU 驱动、权重、Xinference、Factory 训练环境需按机器单独准备，部署脚本不会自动安装它们。

## 能做什么

| 模块 | 说明 |
|------|------|
| 工作台 | 进行中/失败任务、GPU 占用矩阵、近 7 天趋势、本机整卡显存（nvidia-smi）与模型权重对比；统计与待办按当前角色数据范围过滤，15 秒刷新 |
| 数据与训练 | 上传图文 ZIP 或纯文本监督数据（同名版本谱系只挂到本人可见的父版本）；创建 TinyLLaVA 任务（可选节点/GPU）；实验分组、模板、对比 |
| 模型与评估 | 训练完成后自动导出独立 serving UID；一键部署/停止；单模型离线评估；多模型人工对比评估 |
| 推理与调度 | 统一推理（`model=auto`）、能力/场景标签、关键词候选池；公共 `/inference/v1` 使用**个人推理 Key** |
| 算力与监控 | 同步本机 GPU、按卡看训练/部署占用；系统 CPU/内存/磁盘/GPU |
| 系统管理 | RBAC、用户、个人中心（资料、密码、推理 Key）、通知、审计、接口文档 |

角色默认：管理员（全部）、研究员（业务读写、数据范围 `own`）、访客（只读）。`own` 时工作台统计/待办、任务与模型列表、数据集谱系都只看到本人数据（平台种子数据集除外）。工作台「进行中」与任务列表筛选同一口径（等待、准备、运行、保存、停止）。新增页面/按钮时的权限步骤见 [AGENTS.md](AGENTS.md)。

## 技术栈

前端 Vue 3 + Vite + Element Plus；后端 FastAPI + SQLite；认证 JWT；生产 systemd（gunicorn）+ Nginx 反代 `/api/`、`/inference/`。

## 生产部署（Ubuntu）

完整规则见 [docs/deployment-ubuntu.md](docs/deployment-ubuntu.md)。

```bash
# 首次：源码任意目录
sudo bash /你的源码目录/deploy/deploy.sh

# 已安装到 /opt/llm-manager 后更新
sudo bash /opt/llm-manager/deploy/update.sh --skip-apt
```

访问 `http://服务器/`，默认账号 **`admin` / `admin123`**，登录后立刻改密码。生产 `backend/.env` 至少改 `SECRET_KEY`；真实训练设 `TRAINING_BACKEND=tinyllava`，并保证 `TRAINING_NODE_HOST` 与算力节点 `host` 一致。

常用服务：

```bash
sudo systemctl status llm-backend llm-training-worker
sudo systemctl restart llm-backend llm-training-worker
```

脚本不会覆盖已有 `backend/.env` 和生产库。无 TinyLLaVA 环境时会把训练后端标成 `simulated`，只验证管理流程。

## 本地开发

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python init_db.py    # 表结构、RBAC、admin；首次 python run.py 也会自动初始化
python run.py        # http://localhost:8000

cd frontend
npm install
npm run dev          # http://localhost:5173，/api 代理到后端
```

无 GPU 时监控可设 `GPU_ALLOW_MOCK=true`；不要在生产打开。Windows 激活 venv 用 `.venv\Scripts\activate`。

Playwright 工作流（`pw-plan` / `pw-generate` / `pw-heal`）见 [`.codex/`](.codex/)。

## 公共推理 API

不要用登录 JWT。在 **个人中心** 查看/生成个人 Key（`llm-u{用户id}-...`）。模型列表「复制内网/外网调用」会带上当前用户的 Key 和 serving UID。

```bash
# 列出已部署 UID
curl -H "Authorization: Bearer <个人推理 Key>" \
  http://<站点>/inference/v1/models

# 对话；model 填 serving UID，或 auto 走平台调度
curl -X POST http://<站点>/inference/v1/chat/completions \
  -H "Authorization: Bearer <个人推理 Key>" \
  -H "Content-Type: application/json" \
  -d '{"model":"<serving_uid>","messages":[{"role":"user","content":"你好"}]}'
```

内网 Endpoint 指向平台 Nginx，不是 gunicorn 直连端口，也不是 Xinference `:10003`。外网地址按当前请求的 Host / `X-Forwarded-*` 生成。调度、评估、模型页推理测试与公共入口共用每模型并发配额；占满返回 429。详情：[docs/model-scheduling.md](docs/model-scheduling.md)、[docs/api-and-cicd.md](docs/api-and-cicd.md)。登录后也可打开「系统管理 → 接口文档」。

旧环境变量 `INFERENCE_API_KEY` 不再作为公共入口凭证。

## 数据集

| 类型 | 要求 |
|------|------|
| 图文 ZIP | 根目录 `train.json` + `images/`；对话 `human`/`gpt` 成对；带图样本首轮含一个 `<image>` |
| 纯文本 | `.json` / `.jsonl` / `.csv` / `.txt`；`conversations`，或 `prompt`+`response`/`output`/`answer`，或 `instruction`+`output` |

同名再次上传会自动挂到上一可见版本并递增版本号；指定父版本或查看谱系（上游/下游、被哪些任务使用）时，也只展示当前用户可见的记录。上传成功不等于可以训练：训练入队前会再跑一遍格式校验。ZIP 与样本上限见代码 `tinyllava_data.py`（单包 ≤512 MiB 等）。

## TinyLLaVA 训练（单机已验收 P0–P4）

`TRAINING_BACKEND=tinyllava` 时，页面提交后由 `llm-training-worker` 在 Factory 环境执行。完成后自动合并、转 vLLM、注册独立 UID，再在「微调模型」部署。不要把原始 adapter 目录直接当 serving 权重。

| 阶段 | 要点 | 文档 |
|------|------|------|
| P0 | 0.5B 小样本 LoRA、导出、图文对照 | `training/tinyllava/` |
| P1 | 图文 ZIP、队列、日志/loss/checkpoint、取消重试 | [p1](docs/tinyllava-p1-operations.md) |
| P2 | 转换校验、独立 UID、平台图文推理 | [p2](docs/tinyllava-p2-operations.md) |
| P3–P4 | 验证集/早停/续训/双卡/3B；全量、连接器、8-bit QLoRA | [p3-p4](docs/tinyllava-p3-p4-operations.md) |

未做：多机训练、4-bit QLoRA、视觉塔微调、非 Qwen2/Qwen2.5+SigLIP。验收数据是合成样本，只证明工程链路。

显存条显示的是 **整卡 nvidia-smi 占用**。vLLM 会按部署配置 `gpu_memory_utilization` 预留显存，0.5B 权重只有约 1–2 GB，整卡 70% 通常是预留而不是参数把显存用满。

## 主要环境变量

完整列表见 `backend/.env.example`。

| 变量 | 作用 |
|------|------|
| `SECRET_KEY` | JWT，生产必须改 |
| `TRAINING_BACKEND` | `tinyllava` 或 `simulated` |
| `HXPROJECT_XINFERENCE_ENDPOINT` | 后端访问 Xinference，默认 `http://127.0.0.1:10003` |
| `TRAINING_NODE_HOST` / `TRAINING_SERVING_USER` | 与算力节点 host、推理 Linux 账户一致 |
| `GPU_ALLOW_MOCK` | 生产保持 `false` |

## 仓库结构

```
backend/                 FastAPI、RBAC、训练入队、推理代理
frontend/                Vue 控制台
training/tinyllava/      Factory 入口、导出、serving 补丁
deploy/                  systemd、Nginx、deploy.sh / update.sh
docs/                    部署、调度、评估、P1–P4 操作说明
```

## 更多文档

| 文档 | 内容 |
|------|------|
| [docs/deployment-ubuntu.md](docs/deployment-ubuntu.md) | 安装、更新、备份、Nginx、故障 |
| [docs/model-scheduling.md](docs/model-scheduling.md) | 统一推理与 `model=auto` |
| [docs/api-and-cicd.md](docs/api-and-cicd.md) | REST 清单与集成示例 |
| [docs/comparative-evaluation-overview.md](docs/comparative-evaluation-overview.md) | 对比评估 |
| [docs/tinyllava-training-integration-plan.md](docs/tinyllava-training-integration-plan.md) | 训练接入边界 |
