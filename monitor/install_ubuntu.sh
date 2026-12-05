#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

SKIP_INITIAL_SEND=0
if [ "${1:-}" = "--skip-initial-send" ]; then
  SKIP_INITIAL_SEND=1
fi

echo "[1/5] 检查 2GB Swap 虚拟内存（保护 1GiB B1s 虚拟机）..."
if ! swapon --show | grep -q '/swapfile'; then
  if [ ! -f /swapfile ]; then
    sudo fallocate -l 2G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile
  fi
  sudo swapon /swapfile
  if ! grep -q '^/swapfile ' /etc/fstab; then
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
  fi
  echo "  -> Swap 已启用"
else
  echo "  -> Swap 已存在，跳过"
fi

echo "[2/5] 初始化目录与环境变量（已有 .env 将完整保留）..."
mkdir -p "$PROJECT_DIR/data" "$PROJECT_DIR/logs"
if [ ! -f "$PROJECT_DIR/.env" ]; then
  cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
  echo "  -> 已生成 $PROJECT_DIR/.env，请先填入你的 QQ 邮箱 16 位授权码！"
else
  echo "  -> 检测到已有 $PROJECT_DIR/.env，保留现有邮箱授权码配置"
fi

echo "[3/5] 运行全量数据抓取与打分干跑验证 (--dry-run)..."
python3 "$PROJECT_DIR/main.py" --dry-run

echo "[4/5] 安装并重启 systemd 后台定时服务（每周一 / 周四 / 周日 20:30 北京时间）..."
SERVICE_SRC="$PROJECT_DIR/deploy/a-stock-monitor.service"
SERVICE_DST="/etc/systemd/system/a-stock-monitor.service"
sed "s|/home/azureuser/a_stock_monitor|$PROJECT_DIR|g; s|User=azureuser|User=$USER|g" "$SERVICE_SRC" | sudo tee "$SERVICE_DST" >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable a-stock-monitor.service

if grep -q "请在这里填入16位QQ邮箱授权码" "$PROJECT_DIR/.env"; then
  echo ""
  echo "⚠️ 授权码尚未填写，暂未启动发信服务。"
  echo "请先编辑 $PROJECT_DIR/.env 填入 SMTP_AUTH_CODE，然后运行："
  echo "  python3 $PROJECT_DIR/main.py --send-report --label '首次部署汇总打分'"
  echo "  sudo systemctl start a-stock-monitor"
else
  sudo systemctl restart a-stock-monitor.service
  sudo systemctl status a-stock-monitor.service --no-pager
  if [ "$SKIP_INITIAL_SEND" -eq 0 ]; then
    echo ""
    echo "[5/5] 立即执行部署后首次全量汇总打分并发送验证邮件..."
    python3 "$PROJECT_DIR/main.py" --send-report --label "首次部署汇总打分"
    echo "✅ 首次汇总打分邮件已发送！后续将在每周一、周四、周日 20:30（北京时间）自动发送。"
  else
    echo "[5/5] 已按参数跳过首次立即发信。"
  fi
fi
