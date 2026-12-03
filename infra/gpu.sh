#!/usr/bin/env bash
# On your laptop: drive the GPU instance over SSH.
#   GPU_KEY=~/.ssh/ee542-gpu.pem bash infra/gpu.sh <public-ip> <command>
# The public IP changes after every Start in the EC2 console.
#   setup    one time: install vLLM and create the API key on the instance
#   start    after every Start: bge-m3 first, then Qwen3-8B
#   wait     wait until Qwen3-8B is ready, or print why it failed
#   status   GPU memory and the last log lines of both models
#   tunnel   localhost:8001 -> Qwen3-8B, localhost:8002 -> bge-m3 (keep this window open)
#   key      print the API key for LLM_API_KEY in .env
#   ssh      log in to the instance
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
IP="${1:?usage: bash infra/gpu.sh <public-ip> setup|start|wait|status|tunnel|key|ssh}"
CMD="${2:-status}"
KEY="${GPU_KEY:-$HOME/.ssh/ee542-gpu.pem}"
[ -f "$KEY" ] || { echo "SSH key not found: $KEY (set GPU_KEY to your .pem file)"; exit 1; }
OPTS=(-i "$KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10)
HOST="ubuntu@$IP"

case "$CMD" in
  setup)
    scp -q "${OPTS[@]}" "$HERE/setup_gpu.sh" "$HERE/vllm_serve.sh" "$HOST:~/"
    ssh "${OPTS[@]}" "$HOST" 'bash ~/setup_gpu.sh' ;;
  start)
    scp -q "${OPTS[@]}" "$HERE/vllm_serve.sh" "$HOST:~/"
    ssh "${OPTS[@]}" "$HOST" 'bash ~/vllm_serve.sh' ;;
  wait)
    for _ in $(seq 1 60); do
      out=$(ssh "${OPTS[@]}" "$HOST" 'grep -m1 "Application startup complete" ~/vllm.log;
        grep -E "Traceback|out of memory|OutOfMemory|Killed" ~/vllm.log | tail -3;
        tmux has-session -t vllm 2>/dev/null || echo "vLLM is not running"' 2>/dev/null || true)
      if grep -q "Application startup complete" <<<"$out"; then
        ssh "${OPTS[@]}" "$HOST" 'grep -E "Model loading took|KV cache memory|Maximum concurrency" ~/vllm.log | tail -3 | cut -c1-200;
          nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader'
        echo "Ready. Next: bash infra/gpu.sh $IP tunnel"
        exit 0
      fi
      if grep -qE "vLLM is not running|Traceback|out of memory|OutOfMemory|Killed" <<<"$out"; then
        echo "$out" | cut -c1-300
        echo "Qwen3-8B failed to start; see: bash infra/gpu.sh $IP status"
        exit 1
      fi
      sleep 20
    done
    echo "Still loading after 20 minutes; check: bash infra/gpu.sh $IP status"
    exit 1 ;;
  status)
    ssh "${OPTS[@]}" "$HOST" 'nvidia-smi --query-gpu=name,memory.used,memory.total,utilization.gpu --format=csv;
      for f in embed vllm; do echo "--- $f"; tail -n 3 ~/$f.log 2>/dev/null; done' ;;
  tunnel)
    echo "Tunnel up: Qwen3-8B at http://localhost:8001/v1, bge-m3 at http://localhost:8002/v1 (Ctrl-C closes it)"
    exec ssh "${OPTS[@]}" -N -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes \
      -L 8001:localhost:8000 -L 8002:localhost:8002 "$HOST" ;;
  key)
    ssh "${OPTS[@]}" "$HOST" 'cat ~/.vllm_key' ;;
  ssh)
    exec ssh "${OPTS[@]}" "$HOST" ;;
  *)
    echo "Unknown command: $CMD (setup|start|wait|status|tunnel|key|ssh)"
    exit 1 ;;
esac
