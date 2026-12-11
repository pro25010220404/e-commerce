#!/usr/bin/env bash
# ============================================================
# 研选社后端一键部署脚本
# 适用：Alibaba Cloud Linux / CentOS / Rocky / 宝塔服务器
# 用法：sudo bash deploy.sh
# 首次构建会拉取 Docker 镜像并编译，约 3-10 分钟
# ============================================================
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/yanxuan}"
REPO_URL="${REPO_URL:-https://github.com/pro25010220404/e-commerce.git}"
BRANCH="${BRANCH:-main}"
API_PORT="${API_PORT:-8000}"
# 传给 docker compose 做端口插值
export API_PORT

log()  { printf '\033[1;32m[deploy]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[deploy]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[deploy]\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "请用 root 执行：sudo bash deploy.sh"

# ---------- 1. Docker ----------
install_docker() {
  # 注意：Alibaba Cloud Linux 可能用 podman 冒充 docker，输出不含 "Docker version"
  if command -v docker >/dev/null 2>&1 && docker --version 2>/dev/null | head -1 | grep -qi '^docker version'; then
    log "已安装 Docker：$(docker --version)"
    systemctl enable --now docker >/dev/null 2>&1 || true
    return
  fi

  log "安装 Docker CE..."
  # 移除 podman 的 docker 兼容别名，否则会和 docker-ce 的 /usr/bin/docker 冲突
  dnf remove -y podman-docker >/dev/null 2>&1 || yum remove -y podman-docker >/dev/null 2>&1 || true

  if command -v dnf >/dev/null 2>&1; then
    dnf install -y dnf-plugins-core >/dev/null 2>&1 || true
    if ! dnf config-manager --add-repo https://mirrors.aliyun.com/docker-ce/linux/centos/docker-ce.repo >/dev/null 2>&1; then
      # dnf5 的语法
      dnf config-manager addrepo --from-repofile=https://mirrors.aliyun.com/docker-ce/linux/centos/docker-ce.repo >/dev/null 2>&1 || true
    fi
  elif command -v yum >/dev/null 2>&1; then
    yum install -y yum-utils >/dev/null 2>&1 || true
    yum-config-manager --add-repo https://mirrors.aliyun.com/docker-ce/linux/centos/docker-ce.repo >/dev/null 2>&1 || true
  fi

  # Alibaba Cloud Linux 的 VERSION_ID(3/4) 不能直接当 CentOS 仓库版本：3→el8，4→el9
  if [ -f /etc/yum.repos.d/docker-ce.repo ] && [ -f /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    local el=8
    [ "${VERSION_ID%%.*}" = "4" ] && el=9
    sed -i "s/\$releasever/${el}/g" /etc/yum.repos.d/docker-ce.repo || true
  fi

  dnf install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin >/dev/null 2>&1 || true

  # 包管理器装不上时，回退到官方脚本（阿里云镜像）
  if ! command -v docker >/dev/null 2>&1 || ! docker --version 2>/dev/null | head -1 | grep -qi '^docker version'; then
    log "使用官方脚本安装 Docker（阿里云镜像）..."
    curl -fsSL https://get.docker.com | bash -s -- --mirror Aliyun || true
  fi

  command -v docker >/dev/null 2>&1 && docker --version 2>/dev/null | head -1 | grep -qi '^docker version' \
    || die "Docker 安装失败，请检查网络，或改用宝塔面板『Docker』模块安装"
  systemctl enable --now docker
}

install_compose() {
  if docker compose version >/dev/null 2>&1; then
    log "docker compose 可用：$(docker compose version --short 2>/dev/null || echo ok)"
    return
  fi
  log "安装 docker compose 插件..."
  (dnf install -y docker-compose-plugin 2>/dev/null || yum install -y docker-compose-plugin 2>/dev/null) || true
  docker compose version >/dev/null 2>&1 || die "docker compose 插件不可用，请手动安装 docker-compose-plugin"
}

# 国内服务器直连 Docker Hub 常超时；已有自定义配置则不动
setup_mirrors() {
  if [ ! -f /etc/docker/daemon.json ]; then
    log "配置 Docker 镜像加速..."
    mkdir -p /etc/docker
    cat > /etc/docker/daemon.json <<'EOF'
{
  "registry-mirrors": [
    "https://docker.1ms.run",
    "https://docker.m.daocloud.io",
    "https://dockerproxy.net"
  ]
}
EOF
    systemctl restart docker >/dev/null 2>&1 || true
  else
    warn "已存在 /etc/docker/daemon.json，跳过镜像加速配置"
  fi
}

# ---------- 2. swap（1G 内存服务器必须） ----------
setup_swap() {
  if [ -f /swapfile ]; then
    log "swap 已存在，跳过"
    return
  fi
  log "创建 2G swap，防止构建/运行 OOM..."
  fallocate -l 2G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
}

# ---------- 3. 代码 ----------
sync_code() {
  command -v git >/dev/null 2>&1 || {
    (dnf install -y git >/dev/null 2>&1 || yum install -y git >/dev/null 2>&1) || die "git 安装失败"
  }
  if [ -d "$APP_DIR/.git" ]; then
    log "更新代码：$APP_DIR"
    git -C "$APP_DIR" fetch origin "$BRANCH"
    git -C "$APP_DIR" reset --hard "origin/$BRANCH"
  else
    log "克隆代码到 $APP_DIR ..."
    git clone --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
  fi
}

# ---------- 4. 生产环境变量 ----------
gen_env() {
  cd "$APP_DIR/backend"
  if [ -f .env ]; then
    log ".env 已存在，保持不变"
    return
  fi
  log "生成生产 .env（随机 AUTH_SECRET 与数据库密码）..."
  local auth_secret pg_pass
  auth_secret="$(openssl rand -hex 32 2>/dev/null || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  pg_pass="$(openssl rand -hex 16 2>/dev/null || head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  cat > .env <<EOF
APP_ENV=prod
AUTH_SECRET=$auth_secret
TOKEN_TTL_MINUTES=1440
# 前端部署后，把这里换成前端的实际访问地址（逗号分隔，不能写 *）
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
UPLOAD_DIR=/app/data/uploads
TASK_BACKEND=local
CELERY_BROKER_URL=redis://redis:6379/0
CELERY_RESULT_BACKEND=redis://redis:6379/1
ASR_PROVIDER=mock
LLM_PROVIDER=mock
LLM_MODEL=
LLM_API_KEY=
LLM_API_BASE=
EMBEDDING_PROVIDER=mock
DAILY_AI_BUDGET_CENTS=3000
AUTO_CREATE_TABLES=false
POSTGRES_USER=yanxuan
POSTGRES_PASSWORD=$pg_pass
POSTGRES_DB=yanxuan
EOF
  chmod 600 .env
}

# ---------- 5. 启动 ----------
start_services() {
  cd "$APP_DIR/backend"
  log "构建并启动容器（首次约 3-10 分钟）..."
  if ! docker compose up -d --build; then
    warn "构建/启动失败。常见原因：拉取 Docker 镜像超时。"
    warn "处理办法：在宝塔面板安装/配置 Docker 的镜像加速，或更换可用的 registry-mirrors 后重试。"
    exit 1
  fi
}

wait_health() {
  log "等待后端就绪..."
  for _ in $(seq 1 40); do
    if curl -fsS "http://127.0.0.1:${API_PORT}/api/health" >/dev/null 2>&1; then
      log "健康检查通过"
      curl -s "http://127.0.0.1:${API_PORT}/api/health"; echo
      return 0
    fi
    sleep 5
  done
  docker compose -f "$APP_DIR/backend/docker-compose.yml" ps || true
  docker compose -f "$APP_DIR/backend/docker-compose.yml" logs --tail=80 api || true
  die "后端未在预期时间内就绪，请查看上面的日志"
}

open_firewall() {
  if systemctl is-active --quiet firewalld 2>/dev/null; then
    firewall-cmd --permanent --add-port="${API_PORT}/tcp" >/dev/null 2>&1 && firewall-cmd --reload >/dev/null 2>&1 || true
    log "已在 firewalld 放行 TCP ${API_PORT}"
  fi
}

summary() {
  local ip
  ip="$(curl -fsS --max-time 3 https://myip.ipip.net 2>/dev/null | sed -E 's/.*IP：([0-9.]+).*/\1/' || true)"
  [ -n "${ip:-}" ] || ip="<公网IP>"
  echo
  log "部署完成 ✅"
  echo "  本机健康检查 : http://127.0.0.1:${API_PORT}/api/health"
  echo "  公网访问     : http://${ip}:${API_PORT}/api/health"
  echo "  接口文档     : http://${ip}:${API_PORT}/docs"
  echo
  warn "还需要在 阿里云轻量应用服务器控制台 → 防火墙 放行 TCP ${API_PORT}"
  warn "查看日志：cd ${APP_DIR}/backend && docker compose logs -f api"
  warn "更新代码：sudo bash ${APP_DIR}/backend/scripts/deploy.sh"
}

main() {
  install_docker
  install_compose
  setup_mirrors
  setup_swap
  sync_code
  gen_env
  start_services
  wait_health
  open_firewall
  summary
}

main "$@"
