"""Online demo: the public site, with fictional suppliers and Gmail turned off.

    uvicorn api.demo:app --port 8000        # instead of api.main:app (deploy/ does this)
    python -m api.demo seed                 # (re)load the demo data; the site's Reset does the same

What changes against the local app (api/main.py is not modified; this module adapts it):

- Data: the three fictional suppliers in tests/samples/m3_history (Alder, Birch, Cedar), six POs.
  Their first nine emails (last month's orders and this month's confirmations) are loaded with
  the reference answers, so every order starts out fine. The last two emails of each supplier
  (a delay, a price increase, a shortage, and how each gets worse) wait in a demo inbox:
  "Sync inbox" reads those six with the real model, the same extraction as for Gmail mail.
- Gmail: no mailbox can be connected. The mailbox list shows the demo inbox only, and
  approving a draft marks it approved without saving a Gmail draft.
- Playbook uploads work from the site's own pages (the local app accepts them only from
  localhost); requests from other sites are still refused.
- Model calls (chat, drafts, rule preview, sync) are limited per visitor and in total, so the
  API key cannot be run up. The site itself sits behind a password (deploy/Caddyfile).
- Reset restores the demo data instead of emptying the database.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
from collections import defaultdict, deque
from contextlib import closing
from io import BytesIO
from pathlib import Path
from threading import Lock

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import api.main as main
from api.main import app

ROOT = main.ROOT
DEMO_DIR = ROOT / "tests" / "samples" / "m3_history"
INBOX_DIR = ROOT / "data" / "demo_inbox"  # the emails that "arrive" on sync
WAITING = tuple(f"m3-{s}-{n}" for s in ("alder", "birch", "cedar") for n in ("04", "05"))
LOCAL_ORIGINS = {"http://localhost:3100", "http://127.0.0.1:3100"}
GMAIL_OFF = "Gmail is turned off in the online demo. Run the project locally to connect a mailbox (see README)."

# Model calls: per visitor and for the whole site, per sliding hour; and per day for the site.
LIMIT_PER_CLIENT_HOUR = int(os.getenv("DEMO_LIMIT_PER_CLIENT_HOUR", "40"))
LIMIT_SITE_HOUR = int(os.getenv("DEMO_LIMIT_SITE_HOUR", "150"))
LIMIT_SITE_DAY = int(os.getenv("DEMO_LIMIT_SITE_DAY", "600"))
MODEL_ROUTES = (("POST", "/api/chat"), ("POST", "/api/playbook/preview"), ("POST", "/api/sync"),
                ("POST", "/api/reset"))  # a reset embeds the demo emails again


# ---------------------------------------------------------------------- data


def _gold(msg):
    from schema import POExtraction

    path = DEMO_DIR / f"{msg.email_id}.gold.json"
    return [POExtraction.from_dict(g) for g in json.loads(path.read_text(encoding="utf-8"))], 0.0


def seed(*, index: bool = True) -> dict:
    """Empty the database and load the demo: PO list, nine emails, six waiting in the inbox."""
    from ingest.po_import import import_po_list
    from rules import sync_exceptions

    with closing(main.conn()) as c:
        main.db.reset(c)
        main.draft_store.clear(c)
        c.execute("DROP TABLE IF EXISTS playbook_rules")  # uploaded company rules
        c.commit()
    for f in (main.rp.EMAILS_OUT, main.rp.EXTRACTIONS_OUT):
        f.unlink(missing_ok=True)

    with closing(main.conn()) as c:
        result = import_po_list(BytesIO((DEMO_DIR / "po_list.csv").read_bytes()), conn=c, filename="po_list.csv")
        if result.file_errors:
            raise RuntimeError("; ".join(result.file_errors))
        sync_exceptions(c, emails=[])
        c.commit()

    emails = main.rp.load_offline(DEMO_DIR)
    loaded = [m for m in emails if m.email_id not in WAITING]
    main.rp.run(loaded, reset=False, skip_processed=True, extractor=_gold)

    shutil.rmtree(INBOX_DIR, ignore_errors=True)
    INBOX_DIR.mkdir(parents=True)
    for email_id in WAITING:
        for suffix in (".email.json", ".gold.json"):
            shutil.copy(DEMO_DIR / f"{email_id}{suffix}", INBOX_DIR / f"{email_id}{suffix}")

    indexed = {}
    if index:  # RAG vectors for the loaded emails (the embedding model; skipped in tests)
        from rag.index import ensure_index

        with closing(main.conn()) as c:
            indexed = ensure_index(c)
    with closing(main.conn()) as c:
        orders = c.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0]
    return {"orders": orders, "emails": len(loaded), "waiting": len(WAITING), "indexed": indexed}


def waiting() -> int:
    """Demo-inbox emails not read yet."""
    with closing(main.conn()) as c:
        known = set(main.load_emails()) | {r[0] for r in c.execute("SELECT DISTINCT source_email_id FROM extractions")}
    return sum(1 for p in INBOX_DIR.glob("*.email.json") if p.name.removesuffix(".email.json") not in known)


# ------------------------------------------------------------------ requests


def require_same_site(request: Request) -> None:
    """Playbook writes from the site's own pages; never from another site (CSRF)."""
    origin = request.headers.get("origin")
    allowed = LOCAL_ORIGINS | {o.strip().rstrip("/") for o in os.getenv("DEMO_ORIGIN", "").split(",") if o.strip()}
    if (origin is not None and origin not in allowed) or request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Changes are only accepted from the PO Assistant site itself.")


main.require_local_management = require_same_site  # endpoints look the name up at call time


def _replace(method: str, path: str):
    """Swap the route main.py registered for (method, path) with the function below."""
    app.router.routes[:] = [
        r for r in app.router.routes
        if not (getattr(r, "path", None) == path and method in getattr(r, "methods", set()))
    ]
    return getattr(app, method.lower())(path)


DEMO_MAILBOX = {"id": "demo", "address": "Demo inbox (fictional suppliers)", "connected": True,
                "authorized": True, "lastSyncAt": None, "lastError": None}


@app.get("/api/demo")
def demo_info():
    return {"demo": True, "waiting": waiting(), "note": GMAIL_OFF}


@_replace("GET", "/api/mailboxes")
def demo_mailboxes():
    return {"mailboxes": [DEMO_MAILBOX], "defaultMailboxId": "demo", "query": ""}


@_replace("GET", "/api/gmail/status")
def demo_gmail_status():
    return {"account": DEMO_MAILBOX["address"], "authorized": True, "query": ""}


for _path in ("/api/mailboxes/connect", "/api/mailboxes/connections/{session_id}/cancel",
              "/api/mailboxes/{mailbox_id}/default", "/api/mailboxes/{mailbox_id}/disconnect"):
    @_replace("POST", _path)
    def gmail_off():
        raise HTTPException(403, GMAIL_OFF)


@_replace("POST", "/api/sync")
def demo_sync(req: main.SyncRequest | None = None):
    """Read the demo inbox: with the model when a key is set, else with the reference answers."""
    main.SAMPLES = INBOX_DIR  # main._sync and gold_extract_timed read this folder
    source = "samples" if os.getenv("LLM_API_KEY") else "gold"
    result = main.sync(main.SyncRequest(source=source))
    return {**result, "mailboxId": "demo", "mailbox": DEMO_MAILBOX["address"]}


class ApproveBody(BaseModel):
    body: str | None = None


@_replace("POST", "/api/drafts/{draft_id}/approve")
def demo_approve(draft_id: str, req: ApproveBody | None = None):
    """Approve without Gmail: the draft is marked approved; nothing is saved or sent."""
    with closing(main.conn()) as c:
        d = main._draft_or_404(c, draft_id)
        if d.state == "rejected":
            raise HTTPException(409, "This draft was rejected. Write a new one from the order page.")
        if req and req.body is not None:
            if not req.body.strip():
                raise HTTPException(422, "The draft body cannot be empty.")
            d.body = req.body
        d.state = "saved"
        main.draft_store.save(c, d, replace_open=False)
        c.commit()
        return main.draft_store.view(d)


@_replace("POST", "/api/reset")
def demo_reset():
    """Back to the demo data (the local app empties the database instead)."""
    if not main.SYNC_LOCK.acquire(blocking=False):
        raise HTTPException(409, "A sync or reset is running. Try again in a moment.")
    try:
        return {"ok": True, **seed()}
    finally:
        main.SYNC_LOCK.release()


# ---------------------------------------------------------------- model limits


class Limits:
    """Sliding-window counters of model calls, per visitor and for the whole site."""

    def __init__(self, per_client_hour: int, site_hour: int, site_day: int):
        self.per_client_hour, self.site_hour, self.site_day = per_client_hour, site_hour, site_day
        self.clients: dict[str, deque] = defaultdict(deque)
        self.site: deque = deque()
        self.lock = Lock()

    def take(self, client: str, now: float | None = None) -> str | None:
        """Count one call; returns why it is refused, or None."""
        now = time.time() if now is None else now
        with self.lock:
            mine = self.clients[client]
            for q, window in ((mine, 3600), (self.site, 86400)):
                while q and q[0] <= now - window:
                    q.popleft()
            site_hour = sum(1 for t in self.site if t > now - 3600)
            if len(mine) >= self.per_client_hour:
                return "You reached the demo's limit of model calls for this hour. Please try again later."
            if site_hour >= self.site_hour or len(self.site) >= self.site_day:
                return "The demo reached its limit of model calls for now. Please try again later."
            mine.append(now)
            self.site.append(now)
            return None


limits = Limits(LIMIT_PER_CLIENT_HOUR, LIMIT_SITE_HOUR, LIMIT_SITE_DAY)


def _is_model_call(method: str, path: str) -> bool:
    if method == "POST" and path.startswith("/api/orders/") and path.endswith("/draft"):
        return True
    return (method, path) in MODEL_ROUTES


@app.middleware("http")
async def limit_model_calls(request: Request, call_next):
    if _is_model_call(request.method, request.url.path):
        # The proxy in front (deploy/Caddyfile) adds the visitor's address last; earlier
        # entries come from the visitor and could be anything.
        forwarded = request.headers.get("x-forwarded-for", "")
        client = forwarded.split(",")[-1].strip() or (request.client.host if request.client else "?")
        refused = limits.take(client)
        if refused:
            return JSONResponse({"detail": refused}, status_code=429)
    return await call_next(request)


# ------------------------------------------------------------------------ CLI


if __name__ == "__main__":
    if sys.argv[1:] != ["seed"]:
        raise SystemExit("usage: python -m api.demo seed")
    print(json.dumps(seed(), indent=2))
