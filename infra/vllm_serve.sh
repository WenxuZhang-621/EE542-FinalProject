#!/usr/bin/env bash
# ON the GPU instance, after every boot. `bash infra/gpu.sh <ip> start` copies this file and runs it.
# One A10G (24 GB) serves both models, each in its own tmux session, listening on 127.0.0.1 only:
#   embed : BAAI/bge-m3   on port 8002 (10% of GPU memory; it really uses about 1.5 GB)
#   vllm  : Qwen/Qwen3-8B on port 8000 (86%: 15.3 GB of weights + 3.3 GB of KV cache)
# Laptops reach them through the SSH tunnel (`bash infra/gpu.sh <ip> tunnel`) as localhost:8001 and :8002.
# Both check the API key in ~/.vllm_key (set VLLM_API_KEY to replace it). Logs: ~/embed.log, ~/vllm.log
set -uo pipefail
LLM_MODEL=${LLM_MODEL:-Qwen/Qwen3-8B}
EMBED_MODEL=${EMBED_MODEL:-BAAI/bge-m3}
KEY_FILE=~/.vllm_key

if [ -n "${VLLM_API_KEY:-}" ]; then (umask 077; printf '%s\n' "$VLLM_API_KEY" > "$KEY_FILE"); fi
[ -s "$KEY_FILE" ] || { echo "No API key in $KEY_FILE: run setup_gpu.sh first or set VLLM_API_KEY"; exit 1; }
[ -x ~/vllm-env/bin/vllm ] || { echo "vLLM is not installed: run setup_gpu.sh first"; exit 1; }

serve() {  # serve <session-name> <model> <vllm args...>
  local name=$1; shift
  if tmux has-session -t "$name" 2>/dev/null; then echo "$name is already running"; return; fi
  [ -f ~/"$name".log ] && mv ~/"$name".log ~/"$name".log.prev
  tmux new -d -s "$name" ". ~/vllm-env/bin/activate && vllm serve $* --api-key \$(cat $KEY_FILE) 2>&1 | tee ~/$name.log"
  echo "started $name"
}

# bge-m3 first: each vLLM process sizes its KV cache from the GPU memory that is free when it starts.
serve embed "$EMBED_MODEL" --host 127.0.0.1 --port 8002 --gpu-memory-utilization 0.10 --max-model-len 8192 --enforce-eager
for _ in $(seq 1 90); do grep -q "Application startup complete" ~/embed.log 2>/dev/null && break; sleep 5; done
grep -q "Application startup complete" ~/embed.log || { echo "bge-m3 did not come up; see ~/embed.log"; exit 1; }

# Flags tested on 2026-11-29 with vLLM 0.31.0. Keep them:
#   --gpu-memory-utilization 0.86   at 0.80 the KV cache cannot hold one 8192-token request
#   xgrammar + disable_any_whitespace   without them Qwen3-8B can loop on blank lines inside the guided JSON
#   --tool-call-parser hermes   the expediter chat calls tools (search_emails, get_po, ...)
# Do NOT add --safetensors-load-strategy eager: it reads all 15 GB of weights into the 16 GB of RAM
# and the instance hangs (Reboot in the EC2 console recovers it).
serve vllm "$LLM_MODEL" --host 127.0.0.1 --port 8000 --max-model-len 8192 \
  --gpu-memory-utilization 0.86 --max-num-seqs 16 \
  --structured-outputs-config.backend xgrammar --structured-outputs-config.disable_any_whitespace true \
  --enable-auto-tool-choice --tool-call-parser hermes
echo "Qwen3-8B is loading (the first boot downloads about 16 GB). Wait with: bash infra/gpu.sh <ip> wait"
