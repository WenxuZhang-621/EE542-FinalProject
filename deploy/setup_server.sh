#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 24.04 server for the online demo.
# Run it on the server, from the copy deploy.sh made:
#   bash ~/po-assistant/deploy/setup_server.sh <site>
# <site> is the address visitors open, e.g. 203.0.113.7.sslip.io (Caddy gets its HTTPS
# certificate for it).
set -euo pipefail

SITE=${1:?site address, e.g. 203.0.113.7.sslip.io}
APP="$HOME/po-assistant"
NODE_MAJOR=24
PNPM_VERSION=12.8.1

# next build needs more memory than a 2 GB machine has.
if ! swapon --show | grep -q /swapfile; then
    sudo fallocate -l 2G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile
    sudo swapon /swapfile
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

sudo apt-get update -q
sudo apt-get install -y -q python3-venv python3-pip rsync caddy xz-utils

# Node.js from nodejs.org, checked against its published checksum.
if ! command -v node >/dev/null || [ "$(node -p 'process.versions.node.split(".")[0]')" != "$NODE_MAJOR" ]; then
    base="https://nodejs.org/dist/latest-v${NODE_MAJOR}.x"
    tmp=$(mktemp -d)
    curl -fsSL "$base/SHASUMS256.txt" -o "$tmp/SHASUMS256.txt"
    file=$(grep -o "node-v[0-9.]*-linux-x64.tar.xz" "$tmp/SHASUMS256.txt" | head -1)
    curl -fsSL "$base/$file" -o "$tmp/$file"
    (cd "$tmp" && grep " $file\$" SHASUMS256.txt | sha256sum -c -)
    sudo tar -xJf "$tmp/$file" -C /usr/local --strip-components=1
    rm -rf "$tmp"
fi
sudo npm install -g --silent "pnpm@$PNPM_VERSION"

# Backend on 127.0.0.1:8000, frontend on 127.0.0.1:3100; only Caddy is reachable from outside.
sudo tee /etc/systemd/system/po-api.service >/dev/null <<EOF
[Unit]
Description=PO Assistant API (online demo)
After=network.target

[Service]
User=$USER
WorkingDirectory=$APP
EnvironmentFile=$APP/.env
ExecStart=$APP/.venv/bin/uvicorn api.demo:app --host 127.0.0.1 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
EOF

sudo tee /etc/systemd/system/po-web.service >/dev/null <<EOF
[Unit]
Description=PO Assistant web app (online demo)
After=network.target

[Service]
User=$USER
WorkingDirectory=$APP/frontend/.next/standalone
Environment=PORT=3100 HOSTNAME=127.0.0.1 NODE_ENV=production
ExecStart=/usr/local/bin/node server.js
Restart=always

[Install]
WantedBy=multi-user.target
EOF

sed -e "s|{SITE}|$SITE|" "$APP/deploy/Caddyfile" | sudo tee /etc/caddy/Caddyfile >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable po-api po-web caddy
sudo systemctl reload caddy || sudo systemctl restart caddy
echo "Set up. Now create $APP/.env (see deploy/README.md) and run deploy.sh again."
