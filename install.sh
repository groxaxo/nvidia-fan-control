#!/usr/bin/env bash
set -euo pipefail

GREEN="\033[0;32m"
YELLOW="\033[1;33m"
BLUE="\033[0;34m"
NC="\033[0m"

cat <<'ASCII'
 _   _  _   _ ___ _   _  ___    __ _  __ _ _ __ ___
| \ | |/ | | | __| \ | |/ _ \  / _` |/ _` | '__/ _ \
|  \| | | |_| | _||  \| | (_) || (_| | (_| | | |  __/
|_|\__|_|\___/|___|_|\__|\___/  \__, |\__,_|_|  \___|
                                |___/
ASCII

printf "${BLUE}NVIDIA Fan Control Auto-Installer${NC}\n\n"

if [ "$(id -u)" -ne 0 ]; then
  echo "This installer must be run as root (sudo)."
  exit 1
fi

# Determine source script path (same dir as installer or fallback /home/op/nvidia-fan-control.py)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "${SCRIPT_DIR}/nvidia-fan-control.py" ]; then
  SRC="${SCRIPT_DIR}/nvidia-fan-control.py"
elif [ -f /home/op/nvidia-fan-control.py ]; then
  SRC="/home/op/nvidia-fan-control.py"
else
  echo "nvidia-fan-control.py not found in ${SCRIPT_DIR} or /home/op"
  exit 1
fi

DEST="/usr/local/bin/nvidia-fan-control.py"
echo -e "${GREEN}Installing script to ${DEST}${NC}"
cp -f "$SRC" "$DEST"
chmod +x "$DEST"

# Create systemd services
cat > /etc/systemd/system/nvidia-x-headless.service <<'SERVICE'
[Unit]
Description=Headless X server for NVIDIA GPU management
After=nvidia-persistenced.service
Wants=nvidia-persistenced.service

[Service]
Type=simple
User=root
ExecStart=/usr/bin/X :99 -nolisten tcp -ac -noreset -allowMouseOpenFail -novtswitch
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
SERVICE

cat > /etc/systemd/system/nvidia-fan-control.service <<'SERVICE'
[Unit]
Description=NVIDIA GPU Dynamic Fan Control
After=nvidia-x-headless.service
Requires=nvidia-x-headless.service

[Service]
Type=simple
User=root
Environment=DISPLAY=:99
ExecStartPre=/bin/sleep 3
ExecStart=/usr/bin/python3 /usr/local/bin/nvidia-fan-control.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
SERVICE

systemctl daemon-reload
systemctl enable --now nvidia-x-headless.service nvidia-fan-control.service

echo -e "${GREEN}Installation complete. Services enabled and started.${NC}"
echo "Use 'systemctl status nvidia-fan-control.service' to check status."
