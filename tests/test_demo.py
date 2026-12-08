"""api/demo.py: the online demo on a temporary database (fake extractor, offline embeddings).

api.demo changes the shared app (routes, a middleware, the local-only check), so the fixture
loads it fresh for each test and puts everything back afterwards.
"""

from __future__ import annotations

import sys

import pytest
from fastapi.testclient import TestClient

from tests.test_api import client  # noqa: F401  (temporary DB, gold extractor, no Gmail)


@pytest.fixture
def demo(client, tmp_path, monkeypatch):  # noqa: F811
    import api.main as api

    routes, middleware = list(api.app.router.routes), list(api.app.user_middleware)
    local_check, samples = api.require_local_management, api.SAMPLES
    api.app.middleware_stack = None  # let api.demo add its middleware to the started app
    sys.modules.pop("api.demo", None)
    import api.demo as demo

    monkeypatch.setattr(demo, "INBOX_DIR", tmp_path / "demo_inbox")
    import run_pipeline as rp

    monkeypatch.setattr(rp, "extract_timed", demo._gold)  # the "model" answers like the reference
    monkeypatch.setenv("EMBED_MODEL", "hashing")
    demo.client = TestClient(api.app, base_url="https://demo.example.com")
    yield demo
    api.app.router.routes[:] = routes
    api.app.user_middleware[:] = middleware
    api.app.middleware_stack = None
    api.require_local_management, api.SAMPLES = local_check, samples
    sys.modules.pop("api.demo", None)


SITE = {"origin": "https://demo.example.com", "sec-fetch-site": "same-origin"}


def statuses(c):
    return {o["po"]: o["status"] for o in c.get("/api/orders").json()["orders"]}


def test_seed_loads_history_and_leaves_six_emails_waiting(demo):
    c = demo.client
    assert c.post("/api/reset").json()["waiting"] == 6
    assert c.get("/api/demo").json() == {"demo": True, "waiting": 6, "note": demo.GMAIL_OFF}
    before = statuses(c)
    assert len(before) == 6 and set(before.values()) == {"confirmed"}

    r = c.post("/api/sync", json={"source": "gmail", "since": "7d"})
    assert r.status_code == 200, r.text
    assert r.json()["newEmails"] == 6 and r.json()["mailboxId"] == "demo"
    after = statuses(c)
    assert after["PO-M3-ALDER-CURRENT"] == "delayed"
    assert after["PO-M3-BIRCH-CURRENT"] == "price_change"
    assert after["PO-M3-CEDAR-CURRENT"] == "out_of_stock"
    assert c.get("/api/demo").json()["waiting"] == 0
    assert c.post("/api/sync", json={}).json()["newEmails"] == 0

    c.post("/api/reset")  # back to the start, with the six emails waiting again
    assert statuses(c) == before and c.get("/api/demo").json()["waiting"] == 6


def test_gmail_is_off_and_the_demo_inbox_is_the_only_mailbox(demo):
    c = demo.client
    mailboxes = c.get("/api/mailboxes").json()
    assert [m["id"] for m in mailboxes["mailboxes"]] == ["demo"] and mailboxes["defaultMailboxId"] == "demo"
    for path in ("/api/mailboxes/connect", "/api/mailboxes/demo/default", "/api/mailboxes/demo/disconnect",
                 "/api/mailboxes/connections/x/cancel"):
        r = c.post(path, json={}, headers=SITE)
        assert r.status_code == 403 and "turned off" in r.json()["detail"], path


def test_approve_marks_the_draft_without_gmail(demo):
    from contextlib import closing

    import api.main as api
    from schema import FollowUpDraft

    c = demo.client
    c.post("/api/reset")
    with closing(api.conn()) as conn:
        api.draft_store.save(conn, FollowUpDraft(
            draft_id="d-demo", po_number="PO-M3-ALDER-CURRENT", to="sales@alder.example.com",
            subject="Re: PO-M3-ALDER-CURRENT", body="Hello", why="", rule_ids=["3"], email_ids=[],
            language="en", reply_to_email_id="m3-alder-04", thread_id=None, created_at="2026-12-07T00:00:00+00:00"))
        conn.commit()
    r = c.post("/api/drafts/d-demo/approve", json={"body": "Hello, edited"})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "saved" and r.json()["body"] == "Hello, edited"
    assert not r.json().get("gmailDraftId")


def test_playbook_uploads_work_from_the_site_but_not_from_other_sites(demo):
    c = demo.client
    rule = {"rules": [{"title": "Escalate Alder", "text": "Copy ops on Alder delays over 5 days.", "kinds": ["delayed"]}]}
    demo_origin = {"DEMO_ORIGIN": "https://demo.example.com"}
    import os

    os.environ.update(demo_origin)
    try:
        assert c.post("/api/playbook/rules", json=rule, headers=SITE).status_code == 200
        evil = {"origin": "https://evil.example.com", "sec-fetch-site": "cross-site"}
        assert c.post("/api/playbook/rules", json=rule, headers=evil).status_code == 403
    finally:
        del os.environ["DEMO_ORIGIN"]
    c.post("/api/reset")  # reset also removes uploaded rules
    assert not [r for r in c.get("/api/playbook").json()["rules"] if r["origin"] == "uploaded"]


def test_model_calls_are_limited(demo):
    limits = demo.Limits(per_client_hour=2, site_hour=3, site_day=4)
    assert limits.take("a", now=0) is None and limits.take("a", now=1) is None
    assert "this hour" in limits.take("a", now=2)
    assert limits.take("b", now=3) is None
    assert "limit of model calls for now" in limits.take("c", now=4)     # site: 3 per hour
    assert limits.take("a", now=3601) is None                            # an hour later
    assert "for now" in limits.take("d", now=3700)                       # site: 4 per day

    demo.limits = demo.Limits(per_client_hour=1, site_hour=10, site_day=10)
    c = demo.client
    first = c.post("/api/orders/PO-404/draft", json={}, headers={"x-forwarded-for": "1.2.3.4"})
    assert first.status_code != 429
    second = c.post("/api/orders/PO-404/draft", json={}, headers={"x-forwarded-for": "1.2.3.4"})
    assert second.status_code == 429
    assert c.get("/api/orders").status_code == 200  # reading is never limited
