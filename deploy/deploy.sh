#!/usr/bin/env bash
#
# LLM 管理平台 - Ubuntu 一键部署脚本（非 Docker）
#
# 功能：
#   - 安装系统依赖（python venv / nginx / node 等，可跳过）
#   - 创建运行用户、部署目录
#   - 后端：创建 venv、安装依赖、初始化 .env 与数据库
#   - 前端：npm install + build
#   - 安装并启动 systemd 后端服务
#   - 安装并启用 Nginx 站点
#
# 用法：
#   sudo bash deploy/deploy.sh                # 完整部署
#   sudo bash deploy/deploy.sh --skip-apt     # 跳过 apt 安装
#   sudo bash deploy/deploy.sh --skip-frontend  # 跳过前端构建（在本地构建好 dist 时）
#   sudo bash deploy/deploy.sh --update       # 更新模式：拉取依赖、重建、重启服务
#
# 可通过环境变量覆盖默认值：
#   APP_DIR=/opt/llm-manager RUN_USER=llm DOMAIN=example.com sudo -E bash deploy/deploy.sh
#
set -euo pipefail

# 脚本所在仓库根目录（deploy/ 的上一级）
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# ---------- 可配置项 ----------
# 默认就地部署（APP_DIR=当前仓库），避免子目录 rsync 到 /opt/llm-manager 误删源码
APP_DIR="${APP_DIR:-$REPO_DIR}"
RUN_USER="${RUN_USER:-llm}"
RUN_GROUP="${RUN_GROUP:-$RUN_USER}"
DOMAIN="${DOMAIN:-_}"                 # Nginx server_name，默认 _ 匹配任意
BACKEND_PORT="${BACKEND_PORT:-8000}"
GUNICORN_WORKERS="${GUNICORN_WORKERS:-2}"
SERVICE_NAME="llm-backend"
NGINX_SITE="llm-manager"

# ---------- 选项 ----------
SKIP_APT=0
SKIP_FRONTEND=0
UPDATE_MODE=0
for arg in "$@"; do
    case "$arg" in
        --skip-apt) SKIP_APT=1 ;;
        --skip-frontend) SKIP_FRONTEND=1 ;;
        --update) UPDATE_MODE=1 ;;
        -h|--help) grep '^#' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "未知参数: $arg"; exit 1 ;;
    esac
done

# ---------- 工具函数 ----------
log()  { echo -e "\033[1;32m[部署]\033[0m $*"; }
warn() { echo -e "\033[1;33m[警告]\033[0m $*"; }
err()  { echo -e "\033[1;31m[错误]\033[0m $*" >&2; }

require_root() {
    if [[ "$(id -u)" -ne 0 ]]; then
        err "请用 root 运行：sudo bash deploy/deploy.sh"
        exit 1
    fi
}

# 以运行用户身份执行命令
as_user() { sudo -u "$RUN_USER" -H bash -lc "$*"; }

# 等待 apt/dpkg 锁释放（常见于 unattended-upgrades 或其它 apt 任务）
wait_for_apt_lock() {
    local max_wait="${APT_LOCK_WAIT_SEC:-300}"
    local waited=0
    while fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 \
       || fuser /var/lib/apt/lists/lock >/dev/null 2>&1 \
       || fuser /var/lib/dpkg/lock >/dev/null 2>&1; do
        if [[ "$waited" -eq 0 ]]; then
            warn "检测到 apt/dpkg 正被其它进程占用，等待释放（最多 ${max_wait}s）..."
            warn "可另开终端查看：ps aux | grep -E 'apt|dpkg|unattended'"
        fi
        if [[ "$waited" -ge "$max_wait" ]]; then
            err "等待 apt 锁超时。请先结束占用进程后重试，或确认依赖已装好后使用：sudo bash deploy/deploy.sh --skip-apt"
            exit 1
        fi
        sleep 5
        waited=$((waited + 5))
    done
    if [[ "$waited" -gt 0 ]]; then
        log "apt 锁已释放，继续安装..."
    fi
}

# ---------- 各步骤 ----------
install_apt() {
    [[ "$SKIP_APT" -eq 1 ]] && { log "跳过 apt 安装"; return; }
    wait_for_apt_lock
    log "安装系统依赖..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -y
    apt-get install -y python3 python3-venv python3-pip nginx git build-essential python3-dev curl
    if ! command -v node >/dev/null 2>&1 && [[ "$SKIP_FRONTEND" -eq 0 ]]; then
        log "安装 Node.js 18 LTS..."
        curl -fsSL https://deb.nodesource.com/setup_18.x | bash -
        apt-get install -y nodejs
    fi
}

resolve_path() {
    (cd "$1" 2>/dev/null && pwd) || echo "$1"
}

ensure_user_and_dirs() {
    if ! id "$RUN_USER" >/dev/null 2>&1; then
        log "创建运行用户 $RUN_USER ..."
        useradd -r -m -s /bin/bash "$RUN_USER"
    fi
    mkdir -p "$APP_DIR"
    REPO_DIR="$(resolve_path "$REPO_DIR")"
    APP_DIR="$(resolve_path "$APP_DIR")"

    if [[ "$REPO_DIR" == "$APP_DIR" ]]; then
        log "部署目录与仓库一致，跳过代码同步"
    elif [[ "$REPO_DIR" == "$APP_DIR/"* ]] || [[ "$APP_DIR" == "$REPO_DIR/"* ]]; then
        # 子目录 <-> 父目录 之间禁止 rsync --delete，否则会删掉源目录（file has vanished）
        err "仓库与 APP_DIR 存在父子目录关系，不能 rsync 同步。"
        err "请就地部署: cd '$REPO_DIR' && sudo bash deploy/deploy.sh"
        err "或显式指定与仓库无关的 APP_DIR。"
        exit 1
    else
        log "同步代码 $REPO_DIR -> $APP_DIR ..."
        rsync -a --delete \
            --exclude '.git' \
            --exclude 'node_modules' \
            --exclude '.venv' \
            --exclude 'backend/logs' \
            "$REPO_DIR"/ "$APP_DIR"/
    fi
    chown -R "$RUN_USER:$RUN_GROUP" "$APP_DIR"
}

setup_backend() {
    log "配置后端 venv 与依赖..."
    as_user "cd '$APP_DIR/backend' && python3 -m venv .venv && \
        .venv/bin/pip install --upgrade pip && \
        .venv/bin/pip install -r requirements.txt gunicorn"

    # 初始化 .env（仅当不存在时）
    if [[ ! -f "$APP_DIR/backend/.env" ]]; then
        log "生成 .env（含随机 SECRET_KEY 和 INFERENCE_API_KEY）..."
        local secret inference_key
        secret="$(as_user ".venv/bin/python - <<'PY'
import secrets; print(secrets.token_hex(32))
PY" 2>/dev/null || python3 -c 'import secrets;print(secrets.token_hex(32))')"
        inference_key="$(as_user ".venv/bin/python - <<'PY'
import secrets; print('llm-' + secrets.token_urlsafe(32))
PY" 2>/dev/null || python3 -c "import secrets;print('llm-' + secrets.token_urlsafe(32))")"
        cat > "$APP_DIR/backend/.env" <<EOF
SECRET_KEY=$secret
DATABASE_URL=sqlite+aiosqlite:////$APP_DIR/backend/llm_platform.db
UPLOAD_DIR=$APP_DIR/backend/uploads
MODELS_DIR=$APP_DIR/backend/models
LOG_DIR=$APP_DIR/backend/logs
LOG_LEVEL=INFO
LOG_MAX_BYTES=10485760
LOG_BACKUP_COUNT=5
INFERENCE_API_KEY=$inference_key
EOF
        chown "$RUN_USER:$RUN_GROUP" "$APP_DIR/backend/.env"
    else
        log ".env 已存在，跳过生成"
    fi

    # 初始化数据库（仅当 db 文件不存在时）
    if [[ ! -f "$APP_DIR/backend/llm_platform.db" ]]; then
        log "初始化数据库（默认账号 admin/admin123，请登录后立即改密码）..."
        as_user "cd '$APP_DIR/backend' && .venv/bin/python init_db.py"
    else
        log "数据库已存在，跳过初始化"
    fi
}

setup_frontend() {
    [[ "$SKIP_FRONTEND" -eq 1 ]] && { log "跳过前端构建（确保 frontend/dist 已存在）"; return; }
    log "构建前端..."
    as_user "cd '$APP_DIR/frontend' && npm install && npm run build"
}

install_systemd() {
    log "安装 systemd 服务 $SERVICE_NAME ..."
    # 基于仓库模板生成，按当前变量替换路径/用户/worker 数/端口
    sed \
        -e "s|/opt/llm-manager|$APP_DIR|g" \
        -e "s|^User=.*|User=$RUN_USER|" \
        -e "s|^Group=.*|Group=$RUN_GROUP|" \
        -e "s|--workers 2|--workers $GUNICORN_WORKERS|" \
        -e "s|0.0.0.0:8000|0.0.0.0:$BACKEND_PORT|" \
        "$SCRIPT_DIR/llm-backend.service" > "/etc/systemd/system/$SERVICE_NAME.service"
    systemctl daemon-reload
    systemctl enable "$SERVICE_NAME"
    systemctl restart "$SERVICE_NAME"
    sleep 2
    systemctl --no-pager --full status "$SERVICE_NAME" | head -n 12 || true
}

install_nginx() {
    log "安装 Nginx 站点 $NGINX_SITE ..."
    sed \
        -e "s|/opt/llm-manager|$APP_DIR|g" \
        -e "s|server_name your-domain-or-ip;|server_name $DOMAIN;|" \
        -e "s|127.0.0.1:8000|127.0.0.1:$BACKEND_PORT|" \
        "$SCRIPT_DIR/nginx-llm-manager.conf" > "/etc/nginx/sites-available/$NGINX_SITE"
    ln -sf "/etc/nginx/sites-available/$NGINX_SITE" "/etc/nginx/sites-enabled/$NGINX_SITE"
    [[ -e /etc/nginx/sites-enabled/default ]] && rm -f /etc/nginx/sites-enabled/default
    nginx -t
    systemctl reload nginx
}

do_update() {
    log "更新模式：重建并重启..."
    chown -R "$RUN_USER:$RUN_GROUP" "$APP_DIR"
    as_user "cd '$APP_DIR/backend' && .venv/bin/pip install -r requirements.txt gunicorn"
    systemctl restart "$SERVICE_NAME"
    if [[ "$SKIP_FRONTEND" -eq 0 ]]; then
        as_user "cd '$APP_DIR/frontend' && npm install && npm run build"
    fi
    # 同步站点模板，确保新增的 /inference/ 等反向代理规则随更新生效。
    install_nginx
    log "更新完成"
}

# ---------- 主流程 ----------
require_root

if [[ "$UPDATE_MODE" -eq 1 ]]; then
    do_update
    exit 0
fi

install_apt
ensure_user_and_dirs
setup_backend
setup_frontend
install_systemd
install_nginx

log "部署完成！"
echo "----------------------------------------"
echo "  访问地址 : http://${DOMAIN/_/服务器IP}/"
echo "  默认账号 : admin / admin123（请立即修改密码）"
echo "  后端服务 : systemctl status $SERVICE_NAME"
echo "  后端日志 : journalctl -u $SERVICE_NAME -f"
echo "  应用日志 : $APP_DIR/backend/logs/app.log"
echo "----------------------------------------"
