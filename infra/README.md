# infra/ — our own models on an AWS GPU

The extraction model, the expediter clone and the RAG embeddings can all run on our own GPU
instead of a paid API. One **g5.xlarge** (NVIDIA A10G, 24 GB) runs **vLLM** with two models:
`Qwen/Qwen3-8B` for extraction, drafts and chat, and `BAAI/bge-m3` for RAG embeddings.
Laptops reach both through an SSH tunnel. Nothing is exposed on the public internet except SSH.

## Status (deployed and tested on 2026-11-29)

- [x] Service quota "Running On-Demand G and VT instances" = 8 vCPU (us-west-2)
- [x] g5.xlarge running the Deep Learning Base OSS Nvidia Driver GPU AMI (Ubuntu 22.04), driver 595, CUDA 13.2, 100 GB gp3
- [x] vLLM 0.31.0 serves Qwen3-8B (BF16, full precision) and bge-m3 on the same GPU, reached through the tunnel
- [x] `python extract/eval.py --label M4-gpu` against it: **90.9%** field accuracy, 4.9 s per email
- [x] Expediter chat and follow-up drafts run end to end on it (the RAG index is rebuilt with bge-m3 automatically)

## What runs where

```
laptop                                   AWS g5.xlarge (us-west-2), only TCP 22 open
  front end :3100                          vLLM  Qwen/Qwen3-8B  127.0.0.1:8000  (86% of GPU memory)
  FastAPI   :8000  -- SSH tunnel -->       vLLM  BAAI/bge-m3    127.0.0.1:8002  (10%)
            localhost:8001 -> 8000
            localhost:8002 -> 8002
```

GPU memory, from `nvidia-smi` and the vLLM logs: Qwen3-8B weights 15.3 GiB + KV cache 3.3 GiB
(24,144 tokens, about 3 full 8192-token requests at once), bge-m3 about 1.5 GiB;
21,228 of 23,028 MiB in use. Both servers check the same API key.

## Results

Extraction on the 20 hand-written test emails in `tests/samples/` (22 gold POs), as `extract/eval.py`
scored each run when it was made (the Evaluation page re-scores old runs against today's gold answers,
so its older numbers can differ by a point or two):

| Run | Model | Runs on | Field accuracy | Missed POs | Seconds per email |
|---|---|---|---|---|---|
| M2-local-v3 | Qwen3-8B, 4-bit (Q4_K_M) | Laptop | 89.8% | 1 | 3.4 |
| M2-api | gpt-4o-mini | OpenAI API | 97.7% | 0 | 2.4 |
| **M4-gpu** | **Qwen3-8B, BF16** | **AWS g5.xlarge + vLLM** | **90.9%** | **1** | **4.9** |

- M4-gpu per field: PO number, supplier, confirmed date and both quantities 95%; status, unit price and
  currency 91%; original date 82%; change type 77%. On the six M1 emails alone it scores 97%.
- `eval.py` sends one email at a time. vLLM can batch up to 16 requests (`--max-num-seqs 16`);
  throughput with batching is not measured yet.
- Expediter clone on the GPU, with the fictional suppliers in `tests/samples/m3_history/`:
  a chat question that calls `search_emails` answered with sources in 8.4 s;
  follow-up drafts for two orders took 6.6 s and 7.3 s and cited playbook rules and supplier emails.

Cost: about $1.0 per hour while the instance runs; about $8 per month for the 100 GB disk while it is stopped.

## Set up once

1. **Quota**: AWS console → Service Quotas → EC2 → *Running On-Demand G and VT instances* → request 8.
   Approval can take 1–3 days.
2. **Launch**: g5.xlarge, "Deep Learning Base OSS Nvidia Driver GPU AMI (Ubuntu 22.04)", 100 GB gp3,
   a key pair you keep as a `.pem` file, a security group that allows only TCP 22 from your IP.
3. **Install** (from the repository root on your laptop):
   ```sh
   export GPU_KEY=~/.ssh/ee542-gpu.pem      # your key pair file
   bash infra/gpu.sh <public-ip> setup      # vLLM 0.31.0 in ~/vllm-env and an API key in ~/.vllm_key
   ```

## Every time you use it

Start the instance at least 15 minutes before you need it.

1. EC2 console → select the instance → **Start instance**. Copy the new **Public IPv4 address**;
   it changes after every Start. If `ssh` later rejects the host key, AWS has reused that IP:
   run `ssh-keygen -R <public-ip>` and retry.
2. Start both models and wait until Qwen3-8B is ready (the first boot downloads about 16 GB;
   later starts take 3–8 minutes):
   ```sh
   bash infra/gpu.sh <public-ip> start
   bash infra/gpu.sh <public-ip> wait
   ```
3. In a second terminal, open the tunnel and keep that window open:
   ```sh
   bash infra/gpu.sh <public-ip> tunnel
   ```
4. Point the backend at the GPU in `.env` (`bash infra/gpu.sh <public-ip> key` prints the key):
   ```
   LLM_BASE_URL=http://localhost:8001/v1
   LLM_MODEL=Qwen/Qwen3-8B
   LLM_API_KEY=<the key>
   LLM_DISABLE_THINKING=1
   EMBED_BASE_URL=http://localhost:8002/v1
   EMBED_MODEL=BAAI/bge-m3
   EMBED_API_KEY=
   ```
   An empty `EMBED_API_KEY` reuses `LLM_API_KEY`. The same variables can also be set in front of a
   single command instead of in `.env`.
5. Check it: `python extract/eval.py --label <name>`. The run records the endpoint, so the
   Evaluation page shows it as "AWS GPU + vLLM".
6. `bash infra/gpu.sh <public-ip> status` shows GPU memory and the last log lines of both models.
7. **When you are done**: EC2 console → **Stop instance**. Do not choose Terminate, which deletes the disk.

## Lessons from the first deployment

| Problem | Cause | What the scripts do now |
|---|---|---|
| Qwen3-8B refused to start: not enough KV cache | At 80% of GPU memory, the 15.3 GB of weights left too little room for one 8192-token request | 86% for Qwen3-8B; bge-m3 starts first with 10% |
| The instance hung and SSH stopped answering | `--safetensors-load-strategy eager` reads the whole model into the 16 GB of RAM | Flag not used; Reboot in the EC2 console recovers the instance |
| One Chinese test email (016) never finished | Qwen3-8B kept writing blank lines inside the guided JSON | `--structured-outputs-config.backend xgrammar --structured-outputs-config.disable_any_whitespace true` |

## Ports (team convention)

front end 3100 · FastAPI 8000 · Streamlit 8501 · vLLM through the tunnel 8001 · bge-m3 through the tunnel 8002.
