import json
from types import SimpleNamespace

import pytest

from infra.bench import (
    EVIDENCE,
    draft_scores,
    evaluation_summary,
    fixtures,
    read,
    summarize,
    worker,
)


def test_archived_evidence_is_separate_and_reproducible(tmp_path):
    rows = read(EVIDENCE)["runs"]
    paths, digest = fixtures()
    assert all(
        r["dataset_sha256"] == digest and r["emails"] == len(paths) for r in rows
    )
    data = evaluation_summary(live=tmp_path / "missing", ratings=tmp_path / "missing")
    gpu, api = data["comparison"]
    assert gpu["per_minute"] == pytest.approx(60 / 4.9)
    assert gpu["usd_per_thousand"] == pytest.approx(4.9 / 3.6)
    assert api["per_minute"] == 25
    assert api["usd_per_thousand"] == pytest.approx(
        (18633 * 0.15 + 1924 * 0.60) / 20000
    )
    assert data["exceptions"]["detected"] == 27 and data["exceptions"]["recall"] == 0.9
    assert data["exceptions"]["precision"] == 1


def test_api_receipts_and_unknown_usage():
    params = read(EVIDENCE)["pricing"]
    row = dict(
        provider="api",
        seconds_per_email=1,
        emails=1,
        tokens=dict(
            input=1000, cached=500, output=100, basis="Provider token receipts"
        ),
    )
    assert summarize([row], params)[0]["usd_per_thousand"] == pytest.approx(0.1725)
    assert summarize([{**row, "tokens": None}], params)[0]["usd_per_thousand"] is None


def test_buyer_ratings_are_optional_and_real(tmp_path):
    p = tmp_path / "ratings.json"
    assert draft_scores(p)["mean"] is None
    p.write_text(json.dumps([4, 5]))
    assert draft_scores(p) == {"count": 2, "mean": 4.5}
    p.write_text("[6]")
    with pytest.raises(ValueError):
        draft_scores(p)


def test_benchmark_worker_counts_usage_and_keeps_keys_private(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(EVIDENCE.parents[2] / "extract"))
    import extract
    import os

    settings = tmp_path / "api.env"
    settings.write_text("LLM_MODEL=gpt-4o-mini\nLLM_API_KEY=fixture-only\n")
    for key in (
        "LLM_MODEL",
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "LLM_JSON_MODE",
        "LLM_DISABLE_THINKING",
    ):
        monkeypatch.setenv(key, os.environ.get(key, ""))

    def simulated_response(message, *, on_usage):
        on_usage(
            SimpleNamespace(
                prompt_tokens=120, completion_tokens=25, prompt_tokens_details=None
            )
        )
        return []

    monkeypatch.setattr(extract, "extract_one", simulated_response)
    out = tmp_path / "measurement.json"
    worker("api", settings, out)
    run = read(out)
    assert run["tokens"]["input"] == 120 * run["emails"]
    assert run["tokens"]["output"] == 25 * run["emails"]
    assert run["tokens"]["basis"] == "Provider token receipts"
    assert "fixture-only" not in out.read_text()
