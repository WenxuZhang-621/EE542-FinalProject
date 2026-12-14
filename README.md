# PO Assistant

AI follow-up for purchase orders. EE542 Final Project, USC, Fall 2026.

Buyers at small importers track hundreds of purchase orders (POs) by reading supplier emails.
PO Assistant reads them for the buyer: it imports the PO list, extracts what each supplier email
changes (ship dates, delays, short shipments, stock-outs, price changes), flags the orders that
need attention and drafts follow-up emails the way a senior expediter would. The buyer reviews
every draft; nothing is sent automatically.

## Online demo

**https://54.245.148.149.sslip.io**

Test account: **`test@example.com`**, password **`12345678`** (or create your own account).

The demo runs on fictional suppliers with Gmail turned off. Everyone shares the same data, and
**Reset demo data** in the profile menu (top right) starts it over.

1. **Orders → Sync inbox.** The model reads six new supplier emails and flags a delay, a
   stock-out and a price change.
2. Open a flagged order and select **Draft follow-up**. The draft cites the playbook and the
   emails it used; approve, edit or reject it under **Follow-ups**.
3. **Playbook → Add your rules.** Upload a company policy (PDF, Word or text); later drafts
   follow it.
4. **Ask the expediter** (bottom right) about any order.
5. **Evaluation** compares the accuracy and speed of the models we tried.

## How it works

```
Gmail ──▶ ingest/ ──▶ extract/ (LLM) ──▶ rules.py ──▶ SQLite
                                                        │
                       rag/ (embeddings) ◀──────────────┤
                       agent/ (drafts, chat) ◀──────────┤
                                                        ▼
                       frontend/ (Next.js) ◀──▶ api/ (FastAPI)
```

Model calls go to any OpenAI-compatible endpoint: gpt-4o-mini by default, or Qwen3-8B and bge-m3
served with vLLM on our own AWS GPU (`infra/`). Extraction accuracy on 20 fictional test emails
(`tests/samples/`):

| Model | Runs on | Field accuracy | Seconds per email |
|---|---|---|---|
| gpt-4o-mini | OpenAI API | 97.7% | 2.4 |
| Qwen3-8B, BF16 | AWS g5.xlarge (A10G) + vLLM | 90.9% | 4.9 |
| Qwen3-8B, 4-bit | Laptop | 89.8% | 3.4 |

## Run it locally

Needs Python 3.10 or newer, Node.js 20.9.0 or newer and pnpm (`npm install -g pnpm`).

> **Warning:** `python -m api.demo seed` resets the local database and replaces cached
> emails and extraction results in `data/`. Use a fresh clone for the demo if you
> have existing orders, drafts or mailbox data to keep.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env               # set LLM_API_KEY
python -m api.demo seed            # load the fictional demo data into data/
uvicorn api.demo:app --port 8000
```

In a second terminal:

```bash
cd frontend
pnpm install
pnpm dev                           # http://localhost:3100
```

To use your own orders and mailbox, start `uvicorn api.main:app --port 8000` instead, import a PO
list (sample: `frontend/public/samples/po_list_sample.csv`) and connect Gmail under
**Settings → Mailboxes** (see [`ingest/README.md`](ingest/README.md)).

Tests: `python -m pytest -q` (no API key needed) and `cd frontend && pnpm typecheck && pnpm lint`.

## Repository

| Path | What it holds |
|---|---|
| `schema.py`, `rules.py` | Shared data types; the rules that flag delays, shortages, price changes and missing replies |
| [`ingest/`](ingest/README.md) | Gmail sync, attachments, PO list import |
| [`extract/`](extract/README.md) | LLM extraction and its evaluation |
| [`rag/`](rag/README.md) | Email embeddings and search |
| [`agent/`](agent/README.md) | Playbook, company rules, follow-up drafts, chat |
| [`api/`](api/README.md) | FastAPI backend; `api/demo.py` runs the online demo |
| [`frontend/`](frontend/README.md) | Next.js web app |
| [`dashboard/`](dashboard/README.md) | SQLite storage and the Milestone 1 Streamlit page |
| [`infra/`](infra/README.md) | GPU serving on AWS and the benchmark |
| [`deploy/`](deploy/README.md) | Scripts that run the online demo on a server |
| `tests/` | Tests and fictional sample emails with their expected answers |

Secrets (`.env`, `credentials.json`, `token.json`) and `data/` are git-ignored.
