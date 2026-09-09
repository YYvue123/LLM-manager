# Ubuntu 部署与更新（非 Docker）

管理平台使用 systemd 运行 FastAPI，Nginx 托管 Vue 静态页面并代理 `/api/`、`/inference/`。默认安装目录为 `/opt/llm-manager`，运行用户为 `llm`。脚本只部署管理平台；GPU 驱动、模型权重、Xinference 和 TinyLLaVA 训练环境需要按机器配置，不能由管理平台部署脚本自动变出。

## 1. 新服务器首次部署

准备 Ubuntu 22.04 或 24.04、sudo 权限，以及访问 Ubuntu 软件源、NodeSource、PyPI、npm 的网络。脚本使用系统 `/usr/bin/python3`（至少 3.10），避免误用登录用户的 Conda。构建时自动安装 Node.js 22 或保留已安装的更高版本；Node 22 的支持状态见 [Node.js 官方版本表](https://nodejs.org/en/about/previous-releases)。

将完整仓库 clone 或 ZIP 解压到任意源码目录，再执行脚本的绝对路径；无需切换工作目录：

```bash
sudo bash /你的源码目录/deploy/deploy.sh
```

例如 ZIP 解压到 `/tmp/LLM-manager-main`：

```bash
sudo bash /tmp/LLM-manager-main/deploy/deploy.sh
```

最终结构是 `/opt/llm-manager/backend`、`frontend`、`deploy`，不会多套一层 `LLM-manager-main`。即使源目录是 `/opt/llm-manager/LLM-manager-main`，脚本也会先暂存再同步，并保留原始源目录及其中配置。不能将安装目录设为源码目录的子目录；需要就地部署时明确使用 `--in-place`。安装路径须为不含空格的绝对路径。

首次部署完成后访问 `http://服务器IP/`，默认账号 `admin / admin123`，登录后修改密码。

### 自定义安装参数

参数放在 `sudo env` 后面，避免 sudo 丢弃变量：

```bash
sudo env APP_DIR=/opt/llm-manager DOMAIN=example.com \
  BACKEND_BIND=127.0.0.1 BACKEND_PORT=8000 \
  bash /你的源码目录/deploy/deploy.sh
```

| 参数 | 默认值 / 含义 |
|---|---|
| `APP_DIR` | `/opt/llm-manager`；每次操作自定义目录都要传入 |
| `RUN_USER` / `RUN_GROUP` | `llm` / 同用户名 |
| `DOMAIN` | `_`；Nginx 的 server_name，可用域名或 IP |
| `BACKEND_BIND` / `BACKEND_PORT` | `127.0.0.1` / `8000` |
| `GUNICORN_WORKERS` / `GUNICORN_TIMEOUT` | `2` / `300` 秒 |
| `SERVICE_NAME` / `NGINX_SITE` | `llm-backend` / `llm-manager` |
| `STAGE_ROOT` | 子目录提升时的暂存位置，可指定数据盘 |

成功部署后，上述运行参数及源码目录记录在安装目录的 `deploy-settings.json`，不提交 Git。后续运行自动读取，显式环境变量优先；无需每次重填域名和端口。

## 2. .env、数据与迁移规则

- 目标 `backend/.env` 已存在：原样保留，不复制示例覆盖，不重置密钥。
- 目标没有 `.env`，源目录有 `.env`：导入源配置。旧就地部署的默认 SQLite 用 SQLite backup API 复制，uploads/models 中已有目标文件不覆盖。原源目录保留。
- 两边都没有 `.env`：从 `.env.example` 生成，写入随机 JWT/推理密钥、安装目录绝对路径及 INFO 日志级别。
- 新服务器没有默认 TinyLLaVA 环境时，明确设为 `TRAINING_BACKEND=simulated`，训练目录使用应用目录；这只验证管理流程，不等于真实训练可用。
- 同步保护 `.env`、默认 SQLite 及 sidecar、uploads、models、logs、training-runs、虚拟环境、node_modules、dist、Git 元数据和部署设置。不会复制开发数据库覆盖已有生产数据库。

**导入的 `.env` 中绝对路径、外部数据库、模型服务地址不会自动改写。** 换机器迁移真实业务时，需要同时迁移相应数据并核对这些地址。自定义数据库和外部数据盘请单独备份；不要仅复制代码就认为权重和训练环境也已迁移。

## 3. 更新代码的一条命令

Git 安装使用：

```bash
sudo bash /opt/llm-manager/deploy/update.sh --skip-apt
```

`update.sh` 使用调用 sudo 的登录账户执行 Git，先检查已跟踪文件是否有未提交修改，再 `git pull --ff-only`，成功后执行新版本部署脚本。若 `/opt/llm-manager` 是从别处同步而来，会使用已保存且仍存在的 Git 源目录。请保留该源码目录，并为登录账户配置仓库读取权限。遇到修改或分叉会停止，不会强制覆盖。

ZIP 安装可以上传新 ZIP，再执行：

```bash
sudo bash /新源码目录/deploy/deploy.sh --update --skip-apt
```

或者指定可访问的 Git 地址下载更新（私有仓库先配置 SSH key/认证）：

```bash
sudo env REPO_URL=git@github.com:YYvue123/LLM-manager.git BRANCH=main \
  bash /opt/llm-manager/deploy/update.sh --skip-apt
```

ZIP 下载更新的源码暂存目录会打印出来，保留供排错。`deploy.sh --update` 本身只部署当前源码，不执行 Git；需要拉取代码时用 `update.sh`。

更新前自动备份现有 `.env`、默认 SQLite、部署设置、systemd 和站点配置到 `APP_DIR/.deploy-backups/时间-进程号/`。默认 SQLite 使用在线一致性备份。备份不会自动清理；大文件数据目录不在此备份中。更新使用 `npm ci`、安装后端依赖、重建前端、安装并重启后端、等待后端 HTTP 就绪，再处理 Nginx。失败返回非零退出码；不会自动回滚整个版本或数据库。

## 4. Nginx 与网络

默认 Nginx 监听 HTTP 80，后端仅监听本机 8000。`/api/` 和 `/inference/` 转发到后端，保留请求 Host（含 NAT 外部端口），支持流式响应。不要把 Vite 开发代理当作生产代理。

新站点由脚本自动安装、`nginx -t` 校验后启用并重载。脚本只移除发行版默认站点的符号链接，不改其它业务站点；同机有其它站点时应配置独立 `DOMAIN` 并检查端口/域名冲突。

站点首行带 `# Managed by llm-manager deploy.sh` 表示由脚本维护。**手工配置 HTTPS 或自定义 Nginx 前，先删除这一行**；之后脚本保留该站点，并在 `sites-available/llm-manager.candidate` 生成候选配置供合并，仍校验现有 Nginx。旧版本没有该标记的站点同样保留。校验失败时恢复原有站点配置，不重载错误配置。

脚本不会申请证书、修改 DNS/NAT、打开云安全组或自动启用 UFW。外部访问需要管理员放通 HTTP 80；配置 TLS 后再放通 443。如果用了内网穿透/端口映射，外部端口转发至本机 80。

若内网客户端确实要直接访问 8000，可显式设置 `BACKEND_BIND=0.0.0.0`，同时仅向可信网段放行。默认回环监听时，内网推理地址应在 `.env` 的 `HXPROJECT_INFERENCE_PROXY_ENDPOINT` 配置为可访问的 Nginx 入口，例如 `http://192.168.31.10`；不要向客户端发布不可达的内网 8000 地址。新生成的 `.env` 自动填写 Nginx 的 HTTP 基础地址；此变量不包含 `/inference/v1`，应用会追加接口路径。

## 5. 常用选项与排错

| 选项 | 行为 |
|---|---|
| `--skip-apt` | 系统依赖已安装时跳过 apt/Node 安装；普通更新可用 |
| `--skip-frontend` | 使用已有 dist；跨目录时复制源 dist；缺少 index.html 则失败 |
| `--skip-venv` | 跳过 venv/pip，仍处理缺失 .env；用于明确无依赖变化的更新 |
| `--skip-backend` | 完全跳过后端环境配置 |
| `--sync-only` | 只同步代码，不安装服务；须预装 rsync |
| `--skip-systemd` / `--skip-nginx` | 跳过相应服务步骤 |
| `--in-place` | 明确选择在源码目录运行 |

```bash
sudo systemctl status llm-backend nginx
sudo journalctl -u llm-backend -n 80 --no-pager
sudo nginx -t
curl -f http://127.0.0.1:8000/docs
curl -f http://127.0.0.1/
# 无凭证访问应为 401，说明请求已到达推理鉴权
curl -i http://127.0.0.1/inference/v1/models
```

502 查看后端日志；403 检查 Nginx 用户对静态目录的读取/遍历权限；配置候选文件未生效则检查是否为自定义站点。无 GPU 默认不伪造监控数据，真实训练还需按 [TinyLLaVA 运维说明](tinyllava-p1-operations.md) 配置 worker。

## 6. 本次验证范围（2026-09-09）

在现有 Ubuntu 22.04 服务器直接修改并验证：隔离临时目录测试首次布局、子目录提升和旧 SQLite 迁移、重复更新数据/设置保留、缺失 dist 失败、自定义 Nginx 保留；实际执行后端依赖安装、npm ci/build、systemd 重启与 HTTP 就绪检查、Nginx 校验和重载。现有系统包通过 `--skip-apt` 保留；未把这台业务服务器重装为空白系统，因此不宣称完成全新 OS 的 apt 端到端验收。

服务器代码和 GitHub 同步方式见 [服务器开发流程](server-development-workflow.md)。
