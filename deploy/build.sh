#!/usr/bin/env bash
# Runs on the server after deploy.sh copied the code: install, build, seed once, restart.
#   bash ~/po-assistant/deploy/build.sh [--reseed]
set -euo pipefail
cd "$HOME/po-assistant"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

(
    cd frontend
    pnpm install --frozen-lockfile
    pnpm build
    # The standalone server serves neither of these by itself.
    rm -rf .next/standalone/.next/static .next/standalone/public
    cp -r .next/static .next/standalone/.next/static
    cp -r public .next/standalone/public
)

if [ ! -f .env ]; then
    echo "No .env yet: create it (see deploy/README.md), then run this again." >&2
    exit 1
fi
if [ "${1:-}" = "--reseed" ] || [ ! -f data/po.sqlite ]; then
    set -a; . ./.env; set +a
    .venv/bin/python -m api.demo seed
fi
sudo systemctl restart po-api po-web
echo "Deployed."
