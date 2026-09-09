#!/usr/bin/env bash
#
# LLM 管理平台 - Ubuntu 一键部署脚本（非 Docker）
#
# 默认行为：
#   源码可以放在任意目录（含 GitHub zip 解压出的 LLM-manager-main）。
#   脚本把代码同步到 APP_DIR（默认 /opt/llm-manager），再安装依赖、systemd、Nginx。
#
# 用法：
#   sudo bash deploy/deploy.sh                 # 完整部署到 /opt/llm-manager
#   sudo bash deploy/deploy.sh --skip-apt     # 跳过 apt
#   sudo bash deploy/deploy.sh --skip-frontend
#   sudo bash deploy/deploy.sh --update        # 同步代码、重建、重启
#   sudo bash deploy/deploy.sh --in-place     # 就地部署，不拷贝到 /opt/llm-manager
#
# 环境变量：
#   APP_DIR=/opt/llm-manager RUN_USER=llm DOMAIN=example.com sudo -E bash deploy/deploy.sh
#   BACKEND_BIND=127.0.0.1 BACKEND_PORT=8000 sudo -E bash deploy/deploy.sh
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# ---------- 可配置项 ----------
APP_DIR="${APP_DIR:-/opt/llm-manager}"
RUN_USER="${RUN_USER:-llm}"
RUN_GROUP="${RUN_GROUP:-$RUN_USER}"
DOMAIN="${DOMAIN:-_}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
BACKEND_BIND="${BACKEND_BIND:-0.0.0.0}"
GUNICORN_WORKERS="${GUNICORN_WORKERS:-2}"
GUNICORN_TIMEOUT="${GUNICORN_TIMEOUT:-300}"
SERVICE_NAME="${SERVICE_NAME:-llm-backend}"
NGINX_SITE="${NGINX_SITE:-llm-manager}"
SYSTEMD_DIR="${SYSTEMD_DIR:-/etc/systemd/system}"
NGINX_AVAILABLE="${NGINX_AVAILABLE:-/etc/nginx/sites-available}"
NGINX_ENABLED="${NGINX_ENABLED:-/etc/nginx/sites-enabled}"
STAGE_ROOT="${STAGE_ROOT:-}"

# ---------- 选项 ----------
SKIP_APT=0
SKIP_FRONTEND=0
SKIP_BACKEND=0
SKIP_VENV=0
SKIP_SYSTEMD=0
SKIP_NGINX=0
SYNC_ONLY=0
UPDATE_MODE=0
IN_PLACE=0

usage() {
    awk 'NR>1 && /^#/ { sub(/^# ?/, ""); print; next } NR>1 { exit }' "$0"
    cat <<'EOF'

额外选项：
  --in-place         就地部署（APP_DIR=源码目录）
  --sync-only        只同步代码到 APP_DIR，不装依赖、不改 systemd/Nginx
  --skip-backend     跳过 venv / .env / 数据库
  --skip-venv        跳过 venv 与 pip，仍生成缺失的 .env
  --skip-systemd      不安装/不重启后端 systemd
  --skip-nginx       不安装/不重载 Nginx
  -h, --help         显示本说明
EOF
}

for arg in "$@"; do
    case "$arg" in
        --skip-apt) SKIP_APT=1 ;;
        --skip-frontend) SKIP_FRONTEND=1 ;;
        --skip-backend) SKIP_BACKEND=1 ;;
        --skip-venv) SKIP_VENV=1 ;;
        --skip-systemd) SKIP_SYSTEMD=1 ;;
        --skip-nginx) SKIP_NGINX=1 ;;
        --sync-only) SYNC_ONLY=1; SKIP_APT=1; SKIP_FRONTEND=1; SKIP_BACKEND=1; SKIP_SYSTEMD=1; SKIP_NGINX=1 ;;
        --update) UPDATE_MODE=1 ;;
        --in-place) IN_PLACE=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "未知参数: $arg"; usage; exit 1 ;;
    esac
done

if [[ "$IN_PLACE" -eq 1 ]]; then
    APP_DIR="$REPO_DIR"
fi

# ---------- 工具函数 ----------
log()  { echo -e "\033[1;32m[部署]\033[0m $*"; }
warn() { echo -e "\033[1;33m[警告]\033[0m $*"; }
err()  { echo -e "\033[1;31m[错误]\033[0m $*" >&2; }

need_root() {
    [[ "$(id -u)" -eq 0 ]]
}

require_root() {
    if ! need_root; then
        err "请用 root 运行：sudo bash deploy/deploy.sh"
        exit 1
    fi
}

resolve_path() {
    (cd "$1" 2>/dev/null && pwd) || echo "$1"
}

is_subpath() {
    local parent="$1" child="$2"
    [[ "$child" == "$parent"/* ]]
}

as_user() {
    local cmd="$*"
    if [[ "$(id -un)" == "$RUN_USER" ]]; then
        bash -lc "$cmd"
    elif need_root; then
        sudo -u "$RUN_USER" -H bash -lc "$cmd"
    else
        err "当前用户无法以 $RUN_USER 身份执行命令，请使用 sudo"
        exit 1
    fi
}

df_avail_kb() {
    df -Pk "$1" 2>/dev/null | awk 'NR==2 {print $4}'
}

pick_stage_root() {
    local cand avail
    for cand in "$STAGE_ROOT" /data/HxProject/tmp /data/tmp /var/tmp /tmp; do
        [[ -n "$cand" ]] || continue
        mkdir -p "$cand" 2>/dev/null || continue
        [[ -w "$cand" ]] || continue
        avail="$(df_avail_kb "$cand")"
        [[ -n "$avail" && "$avail" -gt 1048576 ]] || continue
        echo "$cand"
        return 0
    done
    echo "${TMPDIR:-/tmp}"
}

assert_repo_layout() {
    if [[ ! -d "$REPO_DIR/backend" || ! -d "$REPO_DIR/frontend" || ! -d "$REPO_DIR/deploy" ]]; then
        err "未在源码目录找到 backend/、frontend/、deploy/：$REPO_DIR"
        err "请在仓库根目录执行：sudo bash deploy/deploy.sh"
        exit 1
    fi
}

ensure_privileges() {
    local need=0
    if [[ "$SKIP_APT" -eq 0 ]]; then need=1; fi
    if [[ "$SKIP_SYSTEMD" -eq 0 && "$SYSTEMD_DIR" == /etc/systemd/system ]]; then need=1; fi
    if [[ "$SKIP_NGINX" -eq 0 && "$NGINX_AVAILABLE" == /etc/nginx/sites-available ]]; then need=1; fi
    if ! id "$RUN_USER" >/dev/null 2>&1; then need=1; fi
    if [[ "$(id -un)" != "$RUN_USER" ]]; then need=1; fi
    if [[ "$need" -eq 1 ]]; then
        require_root
    fi
}

wait_for_apt_lock() {
    local max_wait="${APT_LOCK_WAIT_SEC:-300}"
    local waited=0
    if ! command -v fuser >/dev/null 2>&1; then
        return 0
    fi
    while fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 \
       || fuser /var/lib/apt/lists/lock >/dev/null 2>&1 \
       || fuser /var/lib/dpkg/lock >/dev/null 2>&1; do
        if [[ "$waited" -eq 0 ]]; then
            warn "检测到 apt/dpkg 正被其它进程占用，等待释放（最多 ${max_wait}s）..."
        fi
        if [[ "$waited" -ge "$max_wait" ]]; then
            err "等待 apt 锁超时。可稍后重试，或确认依赖已装好后使用 --skip-apt"
            exit 1
        fi
        sleep 5
        waited=$((waited + 5))
    done
    if [[ "$waited" -gt 0 ]]; then
        log "apt 锁已释放，继续安装..."
    fi
}

rsync_protect_args() {
    cat <<'EOF'
--exclude=.git
--exclude=node_modules
--exclude=.venv
--exclude=frontend/dist
--exclude=backend/logs
--exclude=backend/uploads
--exclude=backend/models
--exclude=backend/.env
--exclude=backend/llm_platform.db
--exclude=backend/llm_platform.db-wal
--exclude=backend/llm_platform.db-shm
--exclude=backend/llm_platform.db-journal
EOF
}

sync_tree() {
    local src="$1" dest="$2"
    local -a extra=()
    mapfile -t extra < <(rsync_protect_args)
    rsync -a --delete "${extra[@]}" "$src"/ "$dest"/
}

# ---------- 各步骤 ----------
install_apt() {
    [[ "$SKIP_APT" -eq 1 ]] && { log "跳过 apt 安装"; return; }
    wait_for_apt_lock
    log "安装系统依赖..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -y
    apt-get install -y python3 python3-venv python3-pip nginx git build-essential python3-dev curl rsync ca-certificates psmisc
    if ! command -v node >/dev/null 2>&1 && [[ "$SKIP_FRONTEND" -eq 0 ]]; then
        log "安装 Node.js 20 LTS..."
        curl -fsSL https://deb.nodesource.com/setup_20.x | bash -
        apt-get install -y nodejs
    fi
    if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
        err "需要 Python 3.10 及以上，当前：$(python3 --version 2>&1)"
        exit 1
    fi
}

ensure_user() {
    if ! id "$RUN_USER" >/dev/null 2>&1; then
        log "创建运行用户 $RUN_USER ..."
        useradd -r -m -s /bin/bash "$RUN_USER"
    fi
}

adjust_owner() {
    if need_root; then
        chown -R "$RUN_USER:$RUN_GROUP" "$APP_DIR"
    elif [[ "$(id -un)" != "$RUN_USER" ]]; then
        warn "非 root，跳过 chown $RUN_USER:$RUN_GROUP $APP_DIR"
    fi
}

ensure_user_and_dirs() {
    ensure_user
    mkdir -p "$APP_DIR"
    REPO_DIR="$(resolve_path "$REPO_DIR")"
    APP_DIR="$(resolve_path "$APP_DIR")"

    log "源码目录: $REPO_DIR"
    log "部署目录: $APP_DIR"

    if [[ "$REPO_DIR" == "$APP_DIR" ]]; then
        log "源码已在部署目录，跳过代码同步"
    elif is_subpath "$REPO_DIR" "$APP_DIR"; then
        err "APP_DIR 不能位于源码目录内部：$APP_DIR"
        err "请改用默认 APP_DIR=/opt/llm-manager，或加 --in-place"
        exit 1
    else
        if ! command -v rsync >/dev/null 2>&1; then
            err "未找到 rsync。请不要加 --skip-apt，或先安装：sudo apt-get install -y rsync"
            exit 1
        fi
        local src="$REPO_DIR"
        local stage=""
        if is_subpath "$APP_DIR" "$REPO_DIR"; then
            local stage_root
            stage_root="$(pick_stage_root)"
            stage="$(mktemp -d "${stage_root}/llm-manager-stage.XXXXXX")"
            log "源码位于部署目录子目录，先拷到临时目录再提升：$REPO_DIR -> $APP_DIR"
            log "临时目录: $stage"
            sync_tree "$REPO_DIR" "$stage"
            src="$stage"
        else
            log "同步代码 $REPO_DIR -> $APP_DIR ..."
        fi
        sync_tree "$src" "$APP_DIR"
        if [[ -n "$stage" ]]; then
            rm -rf "$stage"
            log "已将子目录源码提升到 $APP_DIR"
        fi
    fi
    adjust_owner
}

upsert_env() {
    local file="$1" key="$2" value="$3"
    python3 - "$file" "$key" "$value" <<'PY'
from pathlib import Path
import sys
path, key, value = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
text = path.read_text(encoding="utf-8") if path.exists() else ""
lines = text.splitlines()
replaced = False
out = []
for line in lines:
    if line.startswith(key + "="):
        out.append(f"{key}={value}")
        replaced = True
    else:
        out.append(line)
if not replaced:
    if out and out[-1] != "":
        out.append("")
    out.append(f"{key}={value}")
path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
}

setup_backend() {
    [[ "$SKIP_BACKEND" -eq 1 ]] && { log "跳过后端配置"; return; }
    if [[ "$SKIP_VENV" -eq 0 ]]; then
        log "配置后端 venv 与依赖..."
        as_user "cd '$APP_DIR/backend' && python3 -m venv .venv && \
            .venv/bin/pip install --upgrade pip && \
            .venv/bin/pip install -r requirements.txt gunicorn"
    else
        log "跳过 venv / pip"
    fi

    if [[ ! -f "$APP_DIR/backend/.env" ]]; then
        log "生成 .env（基于 .env.example，写入随机密钥与绝对路径）..."
        local secret inference_key
        secret="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
        inference_key="$(python3 -c 'import secrets; print("llm-" + secrets.token_urlsafe(32))')"
        if [[ -f "$APP_DIR/backend/.env.example" ]]; then
            cp "$APP_DIR/backend/.env.example" "$APP_DIR/backend/.env"
        else
            : > "$APP_DIR/backend/.env"
        fi
        upsert_env "$APP_DIR/backend/.env" SECRET_KEY "$secret"
        upsert_env "$APP_DIR/backend/.env" DATABASE_URL "sqlite+aiosqlite:///$APP_DIR/backend/llm_platform.db"
        upsert_env "$APP_DIR/backend/.env" UPLOAD_DIR "$APP_DIR/backend/uploads"
        upsert_env "$APP_DIR/backend/.env" MODELS_DIR "$APP_DIR/backend/models"
        upsert_env "$APP_DIR/backend/.env" LOG_DIR "$APP_DIR/backend/logs"
        upsert_env "$APP_DIR/backend/.env" LOG_LEVEL "INFO"
        upsert_env "$APP_DIR/backend/.env" INFERENCE_API_KEY "$inference_key"
        upsert_env "$APP_DIR/backend/.env" TINYLLAVA_MODEL_PROFILES "$APP_DIR/training/tinyllava/model-profiles.json"
        if [[ ! -x /data/HxProject/envs/tinyllava_factory/bin/python ]]; then
            upsert_env "$APP_DIR/backend/.env" TRAINING_BACKEND "simulated"
            warn "未检测到 TinyLLaVA 训练环境，TRAINING_BACKEND=simulated"
        fi
        if need_root; then
            chown "$RUN_USER:$RUN_GROUP" "$APP_DIR/backend/.env"
        fi
        chmod 640 "$APP_DIR/backend/.env" 2>/dev/null || true
    else
        log ".env 已存在，跳过生成"
    fi

    if [[ "$SKIP_VENV" -eq 1 ]]; then
        return
    fi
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

render_file() {
    local src="$1" dest="$2"
    python3 - "$src" "$dest" "$APP_DIR" "$RUN_USER" "$RUN_GROUP" "$DOMAIN" "$BACKEND_BIND" "$BACKEND_PORT" "$GUNICORN_WORKERS" "$GUNICORN_TIMEOUT" <<'PY'
from pathlib import Path
import sys
src, dest, app_dir, user, group, domain, bind, port, workers, timeout = sys.argv[1:]
text = Path(src).read_text(encoding="utf-8")
text = text.replace("/opt/llm-manager", app_dir)
text = text.replace("User=llm", f"User={user}")
text = text.replace("Group=llm", f"Group={group}")
text = text.replace("--workers 2", f"--workers {workers}")
text = text.replace("--timeout 300", f"--timeout {timeout}")
text = text.replace("0.0.0.0:8000", f"{bind}:{port}")
text = text.replace("127.0.0.1:8000", f"127.0.0.1:{port}")
import re
text = re.sub(r"(^\s*server_name)\s+[^;]+;", rf"\1 {domain};", text, count=1, flags=re.M)
Path(dest).parent.mkdir(parents=True, exist_ok=True)
Path(dest).write_text(text, encoding="utf-8")
PY
}

install_systemd() {
    [[ "$SKIP_SYSTEMD" -eq 1 ]] && { log "跳过 systemd"; return; }
    local template="$APP_DIR/deploy/llm-backend.service"
    if [[ ! -f "$template" ]]; then
        err "找不到 systemd 模板: $template"
        exit 1
    fi
    log "安装 systemd 服务 $SERVICE_NAME ..."
    render_file "$template" "$SYSTEMD_DIR/$SERVICE_NAME.service"
    if [[ "$SYSTEMD_DIR" == /etc/systemd/system ]]; then
        systemctl daemon-reload
        systemctl enable "$SERVICE_NAME"
        systemctl restart "$SERVICE_NAME"
        sleep 2
        systemctl --no-pager --full status "$SERVICE_NAME" | head -n 12 || true
    else
        log "已写入 $SYSTEMD_DIR/$SERVICE_NAME.service（非系统目录，跳过 systemctl）"
    fi
}

install_nginx() {
    [[ "$SKIP_NGINX" -eq 1 ]] && { log "跳过 Nginx"; return; }
    local template="$APP_DIR/deploy/nginx-llm-manager.conf"
    if [[ ! -f "$template" ]]; then
        err "找不到 Nginx 模板: $template"
        exit 1
    fi
    log "安装 Nginx 站点 $NGINX_SITE ..."
    mkdir -p "$NGINX_AVAILABLE" "$NGINX_ENABLED"
    render_file "$template" "$NGINX_AVAILABLE/$NGINX_SITE"
    ln -sfn "$NGINX_AVAILABLE/$NGINX_SITE" "$NGINX_ENABLED/$NGINX_SITE"
    if [[ "$NGINX_AVAILABLE" == /etc/nginx/sites-available ]]; then
        [[ -e /etc/nginx/sites-enabled/default ]] && rm -f /etc/nginx/sites-enabled/default
        nginx -t
        systemctl reload nginx
    else
        log "已写入 $NGINX_AVAILABLE/$NGINX_SITE（非系统目录，跳过 nginx -t / reload）"
    fi
}

do_update() {
    log "更新模式：同步代码、重建并重启..."
    ensure_user_and_dirs
    setup_backend
    setup_frontend
    install_systemd
    install_nginx
    log "更新完成"
}

# ---------- 主流程 ----------
assert_repo_layout
ensure_privileges

if [[ "$UPDATE_MODE" -eq 1 ]]; then
    do_update
    echo "----------------------------------------"
    echo "  部署目录 : $APP_DIR"
    echo "  访问地址 : http://${DOMAIN/_/服务器IP}/"
    echo "  后端服务 : systemctl status $SERVICE_NAME"
    echo "----------------------------------------"
    exit 0
fi

install_apt
ensure_user_and_dirs
if [[ "$SYNC_ONLY" -eq 1 ]]; then
    log "仅同步代码，已完成"
    echo "  源码目录 : $REPO_DIR"
    echo "  部署目录 : $APP_DIR"
    exit 0
fi
setup_backend
setup_frontend
install_systemd
install_nginx

log "部署完成！"
echo "----------------------------------------"
echo "  源码目录 : $REPO_DIR"
echo "  部署目录 : $APP_DIR"
echo "  访问地址 : http://${DOMAIN/_/服务器IP}/"
echo "  默认账号 : admin / admin123（请立即修改密码）"
echo "  后端服务 : systemctl status $SERVICE_NAME"
echo "  后端日志 : journalctl -u $SERVICE_NAME -f"
echo "  应用日志 : $APP_DIR/backend/logs/app.log"
echo "----------------------------------------"
