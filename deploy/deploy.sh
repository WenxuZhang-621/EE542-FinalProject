#!/usr/bin/env bash
# Copy the code to the demo server and build it there. Run from your laptop:
#   deploy/deploy.sh ubuntu@<server> [path/to/key.pem] [--reseed]
# Only the files Git would publish are copied (git ls-files), so .env, credentials.json,
# token.json and data/ (real emails) never leave your machine.
set -euo pipefail

HOST=${1:?ubuntu@<server>}
KEY=${2:-}
RESEED=${3:-}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SSH="ssh -o StrictHostKeyChecking=accept-new"
[ -n "$KEY" ] && SSH="$SSH -i $KEY"

cd "$ROOT"
git ls-files --cached --others --exclude-standard -z \
    | rsync -az --from0 --files-from=- -e "$SSH" ./ "$HOST:po-assistant/"
# Accuracy runs of the extraction model on the fictional samples (Evaluation page).
[ -f data/eval_runs.jsonl ] && rsync -az -e "$SSH" data/eval_runs.jsonl "$HOST:po-assistant/data/"

if $SSH "$HOST" test -f /etc/systemd/system/po-api.service; then
    $SSH "$HOST" "bash po-assistant/deploy/build.sh $RESEED"
else
    echo "Copied. First time on this server: run deploy/setup_server.sh there (see deploy/README.md)."
fi
