#!/usr/bin/env bash
# Cài repo VatLy_SmartCar lên Pi Zero 2W đang phát WiFi XE-PI (192.168.4.1).
# Chạy trên Pi, bằng user thường (vd iot), từ thư mục gốc repo:
#     bash car/deploy/pi-zero/install.sh            # lần đầu: cần Internet (Ktoxz)
#     bash car/deploy/pi-zero/install.sh --offline  # cập nhật lại service/.env, không cần mạng
# Script KHÔNG đụng tới WiFi XE-PI và pi-manager; chỉ tắt car-web (dùng chung GPIO + cổng 8000).
set -euo pipefail

OFFLINE=0; [[ "${1:-}" == "--offline" ]] && OFFLINE=1
REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
USER_NAME="$(id -un)"
AP_IP="${AP_IP:-192.168.4.1}"
SERVO_PIN="${SERVO_PIN:-4}"
SAFE_PINS="5 6 12 13 19 26"

[[ "$USER_NAME" == root ]] && { echo "Chạy bằng user thường (vd iot), không dùng sudo bash."; exit 1; }
[[ -f "$REPO/car/smartcar/__main__.py" ]] || { echo "Không thấy repo ở $REPO"; exit 1; }
echo "== Repo: $REPO  | user: $USER_NAME | IP web: $AP_IP | servo GPIO$SERVO_PIN"

# 1. Gói hệ thống + môi trường Python
if [[ $OFFLINE == 0 ]]; then
  sudo apt-get update
  sudo apt-get install -y mosquitto python3-venv python3-gpiozero python3-lgpio python3-picamera2
  python3 -m venv --system-site-packages "$REPO/car/.venv"
  "$REPO/car/.venv/bin/pip" install -q -r "$REPO/car/requirements.txt"
  python3 -m venv "$REPO/web/backend/.venv"
  "$REPO/web/backend/.venv/bin/pip" install -q -r "$REPO/web/backend/requirements.txt"
fi

# 2. Mosquitto chỉ nghe trong máy (xe và backend cùng chạy trên Pi)
sudo tee /etc/mosquitto/conf.d/smartcar.conf > /dev/null <<'EOF'
listener 1883 127.0.0.1
allow_anonymous true
EOF
sudo systemctl enable --now mosquitto
sudo systemctl restart mosquitto

# 3. car/.env (giữ file cũ nếu đã có, chỉ ép các giá trị cần cho XE-PI)
ENV="$REPO/car/.env"
[[ -f "$ENV" ]] || cp "$REPO/car/.env.example" "$ENV"
set_env() { if grep -q "^$1=" "$ENV"; then sed -i "s|^$1=.*|$1=$2|" "$ENV"; else echo "$1=$2" >> "$ENV"; fi; }
set_env SMARTCAR_SIM 0
set_env MQTT_HOST localhost
set_env SERVO_PIN "$SERVO_PIN"
# "localhost" -> web tự thay bằng địa chỉ đang mở (chạy được cả ở XE-PI lẫn Ktoxz)
set_env CAMERA_PUBLIC_URL "http://localhost:8001"

# 4. Quyền cho nút "Tắt xe"
echo "$USER_NAME ALL=(root) NOPASSWD: /usr/sbin/poweroff" | sudo tee /etc/sudoers.d/smartcar-poweroff > /dev/null
sudo chmod 440 /etc/sudoers.d/smartcar-poweroff
sudo visudo -cf /etc/sudoers.d/smartcar-poweroff

# 5. Tắt car-web cũ (tranh GPIO + cổng 8000). Bật lại được: sudo systemctl enable --now car-web
if [[ -f /etc/systemd/system/car-web.service ]]; then
  sudo systemctl disable car-web || true
  sudo systemctl stop car-web || true
  sudo systemctl reset-failed car-web || true
fi

# 6. Service. ExecStopPost kéo IN1..IN4 xuống thấp khi xe dừng/lỗi -> bánh không tự quay.
STOP_PINS="ExecStopPost=+/bin/sh -c 'for p in $SAFE_PINS; do pinctrl set \$p op dl; done'"

sudo tee /etc/systemd/system/smartcar.service > /dev/null <<EOF
[Unit]
Description=Smart Car controller
After=mosquitto.service
Wants=mosquitto.service

[Service]
User=$USER_NAME
WorkingDirectory=$REPO/car
EnvironmentFile=$ENV
ExecStart=$REPO/car/.venv/bin/python -m smartcar
$STOP_PINS
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

sudo tee /etc/systemd/system/smartcar-web.service > /dev/null <<EOF
[Unit]
Description=Smart Car web backend
After=mosquitto.service
Wants=mosquitto.service

[Service]
User=$USER_NAME
WorkingDirectory=$REPO/web/backend
# Firebase / Telegram: đặt trong web/backend/.env (dấu "-" = không có file vẫn chạy)
EnvironmentFile=-$REPO/web/backend/.env
Environment=MQTT_HOST=localhost
Environment=SMARTCAR_ID=car01
Environment=FRONTEND_DIR=$REPO/web/frontend/dist
ExecStart=$REPO/web/backend/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

# 7. Pi Manager (đổi mạng XE-PI <-> hotspot, nút mạng trên web gọi tới nó). Chỉ cập nhật nếu đã cài.
if [[ -d /opt/pi-manager ]] && ! cmp -s "$REPO/car/deploy/pi-zero/pi_manager.py" /opt/pi-manager/pi_manager.py; then
  sudo cp "$REPO/car/deploy/pi-zero/pi_manager.py" /opt/pi-manager/pi_manager.py
  sudo systemctl restart pi-manager || true
  echo "== Đã cập nhật Pi Manager"
fi

sudo systemctl daemon-reload
sudo systemctl enable smartcar smartcar-web
sudo systemctl restart smartcar smartcar-web

[[ -f "$REPO/web/frontend/dist/index.html" ]] || \
  echo "!! Chưa có giao diện: build trên laptop rồi scp thư mục dist sang $REPO/web/frontend/"
sleep 3
systemctl --no-pager --lines=0 status mosquitto smartcar smartcar-web || true
echo "== Xong. Mở http://$AP_IP:8000   | log: journalctl -u smartcar -f"
