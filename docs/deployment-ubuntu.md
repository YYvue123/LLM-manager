# Ubuntu 服务器部署文档（非 Docker / 直接部署）

本文档说明如何在 **Ubuntu 服务器** 上以"直接部署"（不使用 Docker）的方式部署 LLM 管理平台。适用于后续需要在同一台服务器上启停真实模型、采集 GPU/NPU 数据的场景。

- 后端：FastAPI + Uvicorn（Python 3.10+），由 systemd 守护
- 前端：Vue 3 + Vite 构建为静态文件，由 Nginx 托管
- 数据库：默认 SQLite（可平滑迁移到 PostgreSQL）
- 进程守护：systemd
- 反向代理：Nginx（统一对外端口，转发 `/api` 到后端）

仓库 `deploy/` 目录已提供现成文件，可直接使用：

| 文件 | 用途 |
|---|---|
| `deploy/deploy.sh` | 一键部署脚本（安装依赖、建用户、装后端/前端、配 systemd 与 Nginx） |
| `deploy/llm-backend.service` | 后端 systemd 服务模板 |
| `deploy/nginx-llm-manager.conf` | Nginx 站点配置模板 |

---

## 〇、一键部署（推荐先试这个）

把代码放到服务器任意目录后，在**仓库根目录**执行：

```bash
# 完整部署（自动安装依赖、建用户、装后端/前端、配 systemd + Nginx）
sudo bash deploy/deploy.sh

# 常用变量可覆盖默认值（部署目录 / 运行用户 / 域名）
APP_DIR=/opt/llm-manager RUN_USER=llm DOMAIN=example.com sudo -E bash deploy/deploy.sh

# 在代码目录内执行即可（默认 APP_DIR=当前仓库，就地部署）：
# cd /opt/llm-manager/LLM-manager-main && sudo bash deploy/deploy.sh

# 已在本地构建好 frontend/dist，跳过前端构建
sudo bash deploy/deploy.sh --skip-frontend

# 已手动装过系统依赖，跳过 apt
sudo bash deploy/deploy.sh --skip-apt

# 更新模式：拉取依赖、重建前端、重启服务，并自动同步、校验及重载 Nginx 配置
sudo bash deploy/deploy.sh --update
```

脚本会自动生成随机 `SECRET_KEY` 与 `INFERENCE_API_KEY` 的 `.env`、初始化数据库（默认账号 `admin/admin123`）。首次部署和后续 `--update` 都会自动写入 Nginx 站点配置，其中包含公网 OpenAI 兼容推理入口 `/inference/`，无需额外手动复制 Nginx 配置。
脚本执行完即可访问。若想了解每一步细节或手动部署，继续阅读下文。

---

## 一、服务器环境要求

| 项目 | 要求 |
|---|---|
| 操作系统 | Ubuntu 20.04 / 22.04 LTS（推荐 22.04） |
| Python | 3.10 及以上 |
| Node.js | 18 LTS 及以上（仅构建前端时需要，可在本地构建后上传） |
| 内存 | ≥ 4 GB（管理平台本身），跑模型另算 |
| GPU（可选） | NVIDIA 驱动 + `nvidia-smi`；昇腾 `npu-smi`。无硬件时平台自动使用 Mock 数据 |
| 网络 | 对外开放 80/443（Nginx），后端 8000 仅本机访问 |

> 说明：平台通过宿主机的 `nvidia-smi` / `npu-smi` 命令采集设备信息。直接部署的好处是这些命令、驱动、模型进程都在同一系统里，无需任何容器穿透配置。

---

## 二、安装系统依赖

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nginx git
# 编译某些 Python 包可能需要
sudo apt install -y build-essential python3-dev
```

确认 Python 版本：

```bash
python3 --version   # 应 >= 3.10
```

（可选）确认 GPU 工具可用：

```bash
nvidia-smi          # NVIDIA
npu-smi info        # 昇腾
```

---

## 三、获取代码

约定部署根目录为 `/opt/llm-manager`，运行用户为 `llm`。

```bash
# 创建专用运行用户（可选，但推荐，避免用 root 跑服务）
sudo useradd -r -m -s /bin/bash llm

# 放置代码
sudo mkdir -p /opt/llm-manager
sudo chown -R llm:llm /opt/llm-manager

# 切换到该用户操作
sudo -iu llm
cd /opt/llm-manager

# 方式 A：git clone
git clone <你的仓库地址> .

# 方式 B：本地打包上传后解压（scp/rsync）
# rsync -av --exclude node_modules --exclude .git ./llm-manager/ llm@server:/opt/llm-manager/
```

---

## 四、部署后端（FastAPI）

### 1. 创建虚拟环境并安装依赖

```bash
cd /opt/llm-manager/backend
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
# 生产用 WSGI/ASGI 进程管理工具
pip install gunicorn
```

### 2. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env`，**生产环境务必修改 `SECRET_KEY`**：

```ini
# 用随机字符串替换，可用 python -c "import secrets;print(secrets.token_hex(32))" 生成
SECRET_KEY=<请替换为随机长字符串>

# 数据库（默认 SQLite，绝对路径更稳妥）
DATABASE_URL=sqlite+aiosqlite:////opt/llm-manager/backend/llm_platform.db

# 目录建议用绝对路径
UPLOAD_DIR=/opt/llm-manager/backend/uploads
MODELS_DIR=/opt/llm-manager/backend/models
LOG_DIR=/opt/llm-manager/backend/logs

# 生产建议降低日志级别
LOG_LEVEL=INFO
LOG_MAX_BYTES=10485760
LOG_BACKUP_COUNT=5

# OpenAI 兼容 Endpoint 的访问密钥，使用随机长字符串
INFERENCE_API_KEY=llm-请替换为随机值
```

### 3. 初始化数据库

```bash
cd /opt/llm-manager/backend
source .venv/bin/activate
python init_db.py
# 输出：数据库初始化完成：表结构、RBAC、默认用户 admin/admin123、示例基础模型
```

> 默认管理员账号：`admin` / `admin123`，**登录后请立即修改密码**。

### 4. 本地试跑（验证后端能启动）

```bash
# 临时前台启动测试
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
# 另开终端：curl http://127.0.0.1:8000/docs 应返回 Swagger 页面
# 验证完按 Ctrl+C 停止
```

### 5. 用 systemd 守护后端

仓库已提供模板 `deploy/llm-backend.service`，可直接安装：

```bash
sudo cp /opt/llm-manager/deploy/llm-backend.service /etc/systemd/system/llm-backend.service
# 如部署路径/用户与默认不同，编辑该文件中的 User/Group/WorkingDirectory/路径
```

模板内容如下（也可手动创建 `/etc/systemd/system/llm-backend.service`）：

```ini
[Unit]
Description=LLM Manager Backend (FastAPI)
After=network.target

[Service]
Type=simple
User=llm
Group=llm
WorkingDirectory=/opt/llm-manager/backend
Environment="PATH=/opt/llm-manager/backend/.venv/bin"
# 多 worker 用 gunicorn + uvicorn worker；如需 WebSocket/SSE 可调整 worker 数
ExecStart=/opt/llm-manager/backend/.venv/bin/gunicorn app.main:app \
    --workers 2 \
    --worker-class uvicorn.workers.UvicornWorker \
    --bind 0.0.0.0:8000 \
    --timeout 300
Restart=always
RestartSec=3
# 日志交给 journald
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

> 注意：当前 `run.py` 里 `reload=True` 仅用于开发，生产请勿使用 `run.py`，应使用上面的 gunicorn 命令。
>
> 若后端启动的模型子进程依赖 GPU，且希望平台能管理这些进程，**不要**对该服务加过严的资源隔离（如 `MemoryMax`、`PrivateDevices=yes`），否则会限制对 GPU 设备的访问。

启用并启动：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now llm-backend
sudo systemctl status llm-backend          # 查看运行状态
sudo journalctl -u llm-backend -f          # 实时查看日志
```

---

## 五、部署前端（Vue + Vite）

前端构建产物是纯静态文件，构建可在**服务器上**或**本地**完成。

### 1. 构建（服务器上构建示例）

```bash
# 安装 Node.js 18（若服务器未装）
curl -fsSL https://deb.nodesource.com/setup_18.x | sudo -E bash -
sudo apt install -y nodejs

cd /opt/llm-manager/frontend
npm install
npm run build      # 产物输出到 frontend/dist
```

> 也可在本地 `npm run build` 后，仅把 `dist/` 上传到服务器，避免在服务器装 Node。

### 2. 用 Nginx 托管 + 反向代理

仓库已提供模板 `deploy/nginx-llm-manager.conf`，可直接安装（记得改 `server_name`）：

```bash
sudo cp /opt/llm-manager/deploy/nginx-llm-manager.conf /etc/nginx/sites-available/llm-manager
```

模板内容如下（也可手动创建 `/etc/nginx/sites-available/llm-manager`）：

```nginx
server {
    listen 80;
    server_name _;  # 保留请求中的域名和端口，平台会据此生成外网 Endpoint

    # 前端静态文件
    root /opt/llm-manager/frontend/dist;
    index index.html;

    # 上传大数据集时放宽限制（按需调整）
    client_max_body_size 1024m;

    # 前端路由（history 模式）回退到 index.html
    location / {
        try_files $uri $uri/ /index.html;
    }

    # API 反向代理到后端
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Host $http_host;
        proxy_set_header X-Forwarded-Port $server_port;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # SSE / 长连接（如训练日志流）需要关闭缓冲
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }

    # OpenAI 兼容的外网推理入口。平台后端会应用模型绑定的提示词模板。
    # /inference/v1/chat/completions -> http://127.0.0.1:8000/inference/v1/chat/completions
    # 不要在防火墙中直接开放 Xinference 的 10003 端口。
    location /inference/ {
        proxy_pass http://127.0.0.1:8000/inference/;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header Authorization $http_authorization;
        proxy_set_header X-Forwarded-Host $http_host;
        proxy_set_header X-Forwarded-Port $server_port;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }
}
```

启用站点：

```bash
sudo ln -s /etc/nginx/sites-available/llm-manager /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default     # 移除默认站点（可选）
sudo nginx -t                                   # 测试配置
sudo systemctl reload nginx
```

> 注意：`vite.config.js` 里的 `proxy` 仅在开发模式 `npm run dev` 生效，生产环境的代理由上面的 Nginx 负责。

### 3. （可选）配置 HTTPS

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.com
```

---

## 六、防火墙

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'    # 放行 80/443
sudo ufw enable
sudo ufw status
```

后端 `8000` 端口供内网程序调用平台推理代理，使用 UFW 时仅向可信内网网段放行，例如 `sudo ufw allow from 192.168.0.0/16 to any port 8000`；不要向公网放行该端口。外网调用应通过 Nginx 的 `/inference/` 入口，并携带 `INFERENCE_API_KEY`。

---

## 七、验证部署

1. 浏览器访问 `http://服务器IP/`，应看到登录页
2. 用 `admin` / `admin123` 登录，**立即修改密码**
3. 进入"系统监控"页面，确认能看到 GPU/设备信息（有真实硬件则为真实数据，否则为 Mock）
4. 检查后端健康：`curl http://127.0.0.1:8000/docs`

---

## 八、日常运维

```bash
# 后端
sudo systemctl restart llm-backend       # 重启
sudo systemctl stop llm-backend          # 停止
sudo journalctl -u llm-backend -f        # 看日志
tail -f /opt/llm-manager/backend/logs/app.log   # 应用日志文件

# 前端（更新代码后重新构建）
cd /opt/llm-manager/frontend && npm run build
sudo systemctl reload nginx

# Nginx
sudo nginx -t && sudo systemctl reload nginx
```

### 更新代码流程

```bash
sudo -iu llm
cd /opt/llm-manager
git pull
# 后端依赖有变化时
cd backend && source .venv/bin/activate && pip install -r requirements.txt
exit
sudo systemctl restart llm-backend
# 前端有变化时
cd /opt/llm-manager/frontend && npm install && npm run build
sudo systemctl reload nginx
```

---

## 九、数据备份

直接部署模式下，关键数据都在文件系统中，定期备份以下内容：

| 数据 | 路径 |
|---|---|
| 数据库 | `/opt/llm-manager/backend/llm_platform.db` |
| 上传的数据集 | `/opt/llm-manager/backend/uploads/` |
| 模型权重 | `/opt/llm-manager/backend/models/` |
| 配置 | `/opt/llm-manager/backend/.env` |

简单备份示例（每天凌晨备份数据库）：

```bash
# crontab -e
0 2 * * * sqlite3 /opt/llm-manager/backend/llm_platform.db ".backup '/backup/llm_$(date +\%F).db'"
```

---

## 十、关于后续对接真实模型（重要）

直接部署模式天然适合"在同一系统启停模型、采集数据"，因为后端进程与模型进程、GPU 驱动在同一台机器、同一用户空间下。建议遵循以下约定：

1. **进程管理**：后端可用 `subprocess` 拉起模型（vLLM / Ollama / Transformers），但要妥善记录子进程 PID，停止时确保彻底释放显存（建议向进程组发送信号 `os.killpg`，避免残留子进程占用显存）。
2. **更稳的方式**：将每个模型注册为独立的 systemd 服务，后端通过 `systemctl start/stop <model>.service` 控制。这样模型生命周期独立于管理平台，重启管理平台不影响在跑的模型。
3. **GPU 数据采集**：现有 `device_info.py` 已通过 `nvidia-smi` / `npu-smi` 采集，直接部署下无需额外配置即可拿到真实数据。
4. **运行用户权限**：确保 `llm` 用户有权限执行 `nvidia-smi`、访问模型权重目录、必要时执行 `systemctl`（可通过 sudoers 精确授权特定命令）。

> 当模型数量增多、需要多机扩展或更强隔离时，可再考虑将"管理平台容器化 + 模型独立服务"的混合架构，本部署文档的 systemd 思路可平滑迁移。

---

## 十一、常见问题

| 现象 | 排查 |
|---|---|
| 访问页面 502 | 后端没起来，看 `journalctl -u llm-backend` |
| 登录接口 404 | Nginx `/api/` 代理未生效，检查 `location /api/` 与 `nginx -t` |
| 前端刷新 404 | 缺少 `try_files ... /index.html`，history 路由回退未配置 |
| 数据库锁错误 | SQLite 并发写瓶颈，迁移到 PostgreSQL（改 `DATABASE_URL`，需装 `asyncpg`） |
| GPU 显示 Mock | 后端进程找不到或无法执行 `nvidia-smi`（systemd 的 PATH 常不含 `/usr/bin`）。在 `backend/.env` 设置 `GPU_ALLOW_MOCK=false`（默认），并视情况加 `NVIDIA_SMI_PATH=/usr/bin/nvidia-smi`；用运行后端的同一用户执行 `which nvidia-smi` 与 `nvidia-smi` 验证 |
| 上传大文件失败 | 调大 Nginx `client_max_body_size` |
```
