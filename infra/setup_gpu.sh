#!/usr/bin/env bash
# One-time setup ON the GPU instance (g5.xlarge, "Deep Learning Base OSS Nvidia Driver GPU AMI (Ubuntu 22.04)").
# `bash infra/gpu.sh <ip> setup` copies this file to the instance and runs it.
#   - installs the vLLM version we tested into ~/vllm-env
#   - creates the API key both model servers check (~/.vllm_key), unless it already exists
set -euo pipefail
VLLM_VERSION=${VLLM_VERSION:-0.31.0}

if ! python3 -c "import ensurepip" 2>/dev/null || ! command -v tmux >/dev/null; then
  sudo apt-get update -q && sudo apt-get install -y -q python3-venv tmux
fi
[ -d ~/vllm-env ] || python3 -m venv ~/vllm-env
~/vllm-env/bin/pip install -q -U pip uv
~/vllm-env/bin/uv pip install --python ~/vllm-env/bin/python "vllm==$VLLM_VERSION"

if [ ! -s ~/.vllm_key ]; then
  (umask 077; python3 -c "import secrets; print(secrets.token_urlsafe(32))" > ~/.vllm_key)
  echo "Created ~/.vllm_key. Clients send it as LLM_API_KEY (bash infra/gpu.sh <ip> key prints it)."
fi

~/vllm-env/bin/python -c "import vllm, torch; print('vllm', vllm.__version__, '| torch', torch.__version__, '| CUDA available:', torch.cuda.is_available())"
echo "Setup done. Next: bash infra/gpu.sh <ip> start"
