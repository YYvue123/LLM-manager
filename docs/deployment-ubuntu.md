# Ubuntu 部署与更新（非 Docker）

管理平台使用 systemd 运行 FastAPI，Nginx 托管 Vue 静态页面并代理 `/api/`、`/inference/`。默认安装目录为 `/opt/llm-manager`，运行用户为 `llm`。脚本只部署管理平台；GPU 驱动、模型权重、Xinference 和 TinyLLaVA 训练环境需要按机器配置，不能由管理平台部署脚本自动变出。

### 同机 NVIDIA 与昇腾

- 用后端服务用户检查 `nvidia-smi`、`npu-smi info` 和 `npu-smi info -m`。可在 `.env` 指定 `NPU_SMI_PATH`。在算力节点页面同步后，同一主机可各有一条 NVIDIA 与昇腾记录。NPU 卡位按驱动逻辑设备编号排序，执行时用逻辑编号绑定实际芯片。
- 昇腾 TinyLLaVA 训练需要为 worker 配置 CANN 环境及 `ASCEND_TRAIN_PYTHON`，该环境应包含版本匹配的 PyTorch、TorchNPU、Transformers、Accelerate 和 TinyLLaVA Factory。当前昇腾执行路径采用 BF16，支持 common 和 LoRA 配方，多卡使用 HCCL。导出验证的 `ASCEND_SERVING_PYTHON` 需包含目标型号支持的 vLLM Ascend 和兼容依赖。
- 模型启停使用 `HXPROJECT_XINFERENCE_ENDPOINT` 指向的 supervisor。按该 supervisor 中注册的地址填写 `ASCEND_XINFERENCE_WORKER`；混用时也填写 `NVIDIA_XINFERENCE_WORKER`，将部署固定到对应厂商的 worker。两类 worker 必须使用各自的推理环境并能读取模型路径。已有 NVIDIA 单厂商安装可继续使用原 runner。
- 验收时用两种厂商各做一次设备同步、空闲与占用校验、指定卡训练和部署、停止后释放。首次接入的昇腾型号和驱动版本需要核对 `npu-smi` 输出，并用真实模型做训练、导出和推理冒烟。当前实时采集与租约作用于管理服务所在主机。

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

## 6. 手动运维命令

以下命令按默认安装目录 `/opt/llm-manager`、运行账户 `llm:llm`、后端端口 `8000` 编写。自定义安装请相应替换。各小节独立使用，不要把所有启停、恢复命令连在一起执行。修改配置、恢复数据或停止服务前，先确认没有正在执行的训练/推理任务，并安排维护窗口。

### 6.1 服务状态、启停与开机启动

```bash
# 查看实际单元、覆盖配置、运行用户和工作目录
sudo systemctl status llm-backend nginx --no-pager
sudo systemctl cat llm-backend
sudo systemctl show llm-backend -p User -p WorkingDirectory -p ExecStart

# 根据需要单独执行某一项
sudo systemctl start llm-backend
sudo systemctl stop llm-backend
sudo systemctl restart llm-backend
sudo systemctl enable llm-backend nginx
sudo systemctl disable llm-backend

# 编辑 systemd 单元后必须重新加载，再重启后端
sudo systemctl edit llm-backend
sudo systemctl daemon-reload
sudo systemctl restart llm-backend
```

`systemctl edit` 写入 drop-in；设置环境变量时放在 `[Service]` 下，例如 `Environment="TMPDIR=/数据盘/tmp"`，并事先创建目录、赋予 `llm` 写权限。部署脚本会重写主单元，但保留 drop-in。仅修改 `.env` 不需要 `daemon-reload`，需要重启读取该配置的进程。

若已安装真实训练 worker，可单独检查和管理：

```bash
sudo systemctl status llm-training-worker --no-pager
sudo journalctl -u llm-training-worker -n 100 --no-pager
# 仅在没有活动训练任务的维护窗口执行
sudo systemctl restart llm-training-worker
```

worker 的 `KillMode=control-group` 会影响它的训练子进程，不要在训练进行中随意停止或重启。

### 6.2 日志、端口和健康检查

```bash
# 实时日志（Ctrl+C 退出查看，不会停止服务）
sudo journalctl -u llm-backend -f
sudo tail -f /opt/llm-manager/backend/logs/app.log

# 最近一小时的后端错误及 Nginx 日志
sudo journalctl -u llm-backend --since '1 hour ago' -p warning --no-pager
sudo tail -n 100 /var/log/nginx/error.log
sudo tail -n 100 /var/log/nginx/access.log

# 监听、配置和磁盘空间
sudo ss -lntp
sudo nginx -t
df -h /opt/llm-manager

# 后端、页面、前端路由回退
curl -fsS -o /dev/null -w 'backend: %{http_code}\n' http://127.0.0.1:8000/docs
curl -fsS -o /dev/null -w 'frontend: %{http_code}\n' http://127.0.0.1/
curl -fsS -o /dev/null -w 'docs via nginx: %{http_code}\n' http://127.0.0.1/docs
curl -fsS -o /dev/null -w 'history: %{http_code}\n' http://127.0.0.1/login
# 预期 422：未提供登录字段；用于确认 /api/ 已到达后端
curl -sS -o /dev/null -w 'login validation: %{http_code}\n' \
  -H 'Content-Type: application/json' -d '{}' http://127.0.0.1/api/auth/login
# 预期 401：未提供推理凭证
curl -sS -o /dev/null -w 'inference auth: %{http_code}\n' \
  http://127.0.0.1/inference/v1/models
```

域名站点检查时可给 curl 添加 `-H 'Host: example.com'`。页面 200 只说明静态页面可访问；422/401 用于检查路由及鉴权链路，不代表已验证真实模型推理。排查静态文件 403 可执行 `namei -l /opt/llm-manager/frontend/dist/index.html` 检查每层目录权限。

### 6.3 手动修改 .env 与部署参数

```bash
# 先留一份仅管理员可读的配置备份
sudo install -d -m 700 /var/backups/llm-manager
sudo install -m 600 /opt/llm-manager/backend/.env \
  "/var/backups/llm-manager/backend.env.$(date +%Y%m%d-%H%M%S)"
sudoedit /opt/llm-manager/backend/.env
sudo chown llm:llm /opt/llm-manager/backend/.env
sudo chmod 640 /opt/llm-manager/backend/.env
sudo systemctl restart llm-backend
```

真实训练相关参数变更时，还需要在无活动任务时重启 `llm-training-worker`。不要重新运行 `cp .env.example .env` 覆盖现有配置，也不要把 `.env` 内容粘贴到工单或 Git。

域名、监听端口等部署参数通过脚本更新并保存，避免只改生成文件后被下次部署覆盖：

```bash
sudo env DOMAIN=example.com BACKEND_BIND=127.0.0.1 BACKEND_PORT=8000 \
  bash /opt/llm-manager/deploy/deploy.sh --update --skip-apt --skip-venv --skip-frontend
```

自定义 Nginx 站点仍需手动合并候选配置；更改域名或 HTTP/HTTPS 地址后，也应检查 `.env` 中显式设置的 `HXPROJECT_INFERENCE_PROXY_ENDPOINT`。

### 6.4 完全手动更新代码、依赖与前端

优先使用第 3 节的一键更新。需要拆开执行时，先按下一节备份。以下假设安装目录本身就是 Git 工作区，Git 命令使用有仓库权限的登录账户执行：

```bash
cd /opt/llm-manager
git status --short
git log -1 --oneline  # 记下更新前版本，便于回退
git pull --ff-only

# 安装后端依赖，保持与生产虚拟环境一致
sudo -u llm -H bash -c 'cd /opt/llm-manager/backend && .venv/bin/python -m pip install -r requirements.txt gunicorn'

# 依锁文件安装前端依赖并构建
sudo -u llm -H bash -c 'cd /opt/llm-manager/frontend && npm ci && npm run build'

# 后端启动会执行现有数据库初始化/迁移逻辑；不要删除数据库重新初始化
sudo systemctl restart llm-backend
sudo nginx -t && sudo systemctl reload nginx
```

如果源码在安装目录外，不要对两者执行裸 `rsync --delete`，应在拉取源码后运行那份源码的 `deploy.sh --update`，使用脚本的数据保护规则。手动构建不会自动更新 systemd/Nginx 模板；模板变更时应使用部署脚本，或审查后手动合并。依赖安装/构建有失败就停止，修复后再重启，并执行 6.2 的检查。

### 6.5 手动备份数据库与文件

自动更新备份位于 `/opt/llm-manager/.deploy-backups/`。手动建立备份可执行以下完整命令；使用 Python SQLite backup API，避免直接复制运行中的 `.db` 漏掉 WAL 数据：

```bash
sudo /usr/bin/python3 - <<'BACKUP'
from pathlib import Path
from datetime import datetime
import shutil
import sqlite3

app = Path('/opt/llm-manager')
root = Path('/var/backups/llm-manager')
root.mkdir(parents=True, exist_ok=True)
root.chmod(0o700)
target = root / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
target.mkdir(mode=0o700)
shutil.copy2(app / 'backend/.env', target / 'backend.env')
with sqlite3.connect('file:/opt/llm-manager/backend/llm_platform.db?mode=ro', uri=True) as src:
    with sqlite3.connect(target / 'llm_platform.db') as dst:
        src.backup(dst)
for source in [app / 'deploy-settings.json',
               Path('/etc/systemd/system/llm-backend.service'),
               Path('/etc/nginx/sites-available/llm-manager')]:
    if source.is_file():
        shutil.copy2(source, target / source.name)
print('Backup:', target)
BACKUP
```

此命令仅适用于默认本地 SQLite；使用外部数据库时采用对应数据库的备份工具。上传、模型、训练产物和 systemd drop-in 另行备份到有足够空间的数据盘，例如：

```bash
# 替换成实际备份磁盘；源/目标方向不要颠倒
sudo mkdir -p /mnt/backup/llm-manager/uploads /mnt/backup/llm-manager/models
sudo rsync -a /opt/llm-manager/backend/uploads/ /mnt/backup/llm-manager/uploads/
sudo rsync -a /opt/llm-manager/backend/models/ /mnt/backup/llm-manager/models/
sudo systemctl cat llm-backend > "$HOME/llm-backend-effective.txt"
```

`/data/HxProject` 等外部模型/训练目录按实际 `.env` 另行备份。文件与数据库的跨资源一致备份需停止相关写入；上面的在线 SQLite 备份只保证数据库快照自身一致。历史备份需定期转移、检查可恢复性及按保留策略清理。

### 6.6 数据恢复与版本回退

恢复会覆盖现有数据。先确认备份版本、保存当前数据，并在维护窗口停止后端和已安装的训练 worker，防止恢复期间继续写入。以下 `BACKUP_DIR` 必须替换为**具体且已检查的备份目录**：

```bash
(
set -e  # 任一步失败即退出本段恢复操作
BACKUP_DIR=/var/backups/llm-manager/替换为备份时间目录
sudo test -f "$BACKUP_DIR/llm_platform.db"
sudo test -f "$BACKUP_DIR/backend.env"
# 仅停止当前正在运行的 worker，恢复时保持它原来的启停状态
WORKER_WAS_ACTIVE=0
if systemctl is-active --quiet llm-training-worker; then
  WORKER_WAS_ACTIVE=1
  sudo systemctl stop llm-training-worker
fi
sudo systemctl stop llm-backend

# 归档当前数据库及 sidecar，保留回退依据；不删除它们
RECOVERY_DIR="/var/backups/llm-manager/before-restore-$(date +%Y%m%d-%H%M%S)"
sudo install -d -m 700 "$RECOVERY_DIR"
for file in /opt/llm-manager/backend/llm_platform.db \
            /opt/llm-manager/backend/llm_platform.db-wal \
            /opt/llm-manager/backend/llm_platform.db-shm \
            /opt/llm-manager/backend/llm_platform.db-journal; do
  if sudo test -f "$file"; then sudo mv -- "$file" "$RECOVERY_DIR/"; fi
done
sudo install -m 600 /opt/llm-manager/backend/.env "$RECOVERY_DIR/backend.env"
sudo install -o llm -g llm -m 640 "$BACKUP_DIR/llm_platform.db" /opt/llm-manager/backend/llm_platform.db
sudo install -o llm -g llm -m 640 "$BACKUP_DIR/backend.env" /opt/llm-manager/backend/.env

sudo systemctl start llm-backend
if [ "$WORKER_WAS_ACTIVE" -eq 1 ]; then
  sudo systemctl start llm-training-worker
fi
)
```

任何一步失败都应停止后续操作；恢复完成后检查日志和 6.2 的 HTTP 接口，必要时同步恢复对应 uploads/models/训练产物。恢复备份 `.env` 会恢复旧密钥和路径，需确认客户端配置匹配。

代码回退先用 `git log --oneline -n 20` 选择已知正常版本，确认 `git status --short` 无待保留修改，再创建本地恢复分支部署；不要 `git reset --hard` 或强推：

```bash
cd /opt/llm-manager
GOOD_COMMIT=替换为已验证的提交哈希
git switch -c "codex/recovery-$(date +%Y%m%d-%H%M%S)" "$GOOD_COMMIT"
sudo bash deploy/deploy.sh --update --skip-apt
```

检查目标版本自带部署脚本是否支持这些选项。代码回退不会撤销数据库迁移；如有不兼容迁移，须先准备与目标代码匹配的数据备份。恢复分支部署使用 `deploy.sh`，不要调用会拉取远程的 `update.sh`；恢复到 main 的流程同样需要检查代码/数据库兼容性。

### 6.7 手动维护 Nginx

```bash
sudo install -d -m 700 /var/backups/llm-manager
sudo cp -a /etc/nginx/sites-available/llm-manager \
  "/var/backups/llm-manager/nginx.$(date +%Y%m%d-%H%M%S).conf"
# 自定义前删除首行 Managed by 标记，再编辑；参考第 4 节
sudoedit /etc/nginx/sites-available/llm-manager
sudo nginx -t && sudo systemctl reload nginx

# 比较脚本生成的候选配置（有差异时 diff 返回 1 属正常）
sudo diff -u /etc/nginx/sites-available/llm-manager \
  /etc/nginx/sites-available/llm-manager.candidate
```

`nginx -t` 失败时不要重载；修复或恢复刚备份的站点后再校验。HTTPS 证书、DNS、云安全组和端口映射属于外部配置，站点脚本不会自动维护。

## 7. 本次验证范围（2026-09-09）

在现有 Ubuntu 22.04 服务器直接修改并验证：隔离临时目录测试首次布局、子目录提升和旧 SQLite 迁移、重复更新数据/设置保留、缺失 dist 失败、自定义 Nginx 保留；实际执行后端依赖安装、npm ci/build、systemd 重启与 HTTP 就绪检查、Nginx 校验和重载。现有系统包通过 `--skip-apt` 保留；未把这台业务服务器重装为空白系统，因此不宣称完成全新 OS 的 apt 端到端验收。

服务器代码和 GitHub 同步方式见 [服务器开发流程](server-development-workflow.md)。
