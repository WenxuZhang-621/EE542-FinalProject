"""Compare serial extraction on the same checked-in bilingual fixtures."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory, NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "tests" / "samples"
EVIDENCE = ROOT / "infra" / "evidence" / "m4.json"
LIVE = ROOT / "data" / "provider_benchmark.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")
    Path(f.name).replace(path)


def fixtures():
    paths = sorted(SAMPLES.glob("*.email.json"))
    if not paths:
        raise ValueError("No benchmark fixtures")
    canonical = json.dumps([read(p) for p in paths], sort_keys=True, ensure_ascii=False)
    return paths, hashlib.sha256(canonical.encode()).hexdigest()


def token_projection():
    """Count representative prompt/schema and gold-output tokens, excluding wire overhead."""
    import tiktoken

    sys.path.insert(0, str(ROOT / "extract"))
    from extract import SYSTEM_PROMPT, RESPONSE_SCHEMA, _user_message
    from schema import EmailMessage

    enc = tiktoken.get_encoding("o200k_base")
    compact = lambda obj: json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    fixed = len(enc.encode(SYSTEM_PROMPT)) + len(enc.encode(compact(RESPONSE_SCHEMA)))
    inp = out = 0
    paths, signature = fixtures()
    for p in paths:
        inp += fixed + len(enc.encode(_user_message(EmailMessage.from_dict(read(p)))))
        gold = read(p.with_name(p.name.replace(".email.json", ".gold.json")))
        for item in gold:
            item.pop("source_email_id", None)
        out += len(enc.encode(compact({"orders": gold})))
    return dict(
        input=inp,
        output=out,
        cached=0,
        basis="fixture projection",
        dataset_sha256=signature,
        emails=len(paths),
    )


def summarize(rows, pricing):
    results = []
    for r in rows:
        seconds = r["seconds_per_email"]
        if not math.isfinite(seconds) or seconds <= 0 or r["emails"] <= 0:
            raise ValueError(
                "A benchmark requires positive elapsed time and email count"
            )
        kind = r["provider"]
        usage = r.get("tokens")
        if kind == "gpu":
            cost = pricing["gpu_hour"] * seconds * 1000 / 3600
            basis = "Active GPU compute only"
        elif kind == "api" and usage is not None:
            amount = (
                (usage["input"] - usage["cached"]) * pricing["input_million"]
                + usage["cached"] * pricing["cached_million"]
                + usage["output"] * pricing["output_million"]
            )
            cost = amount / 1000000 * 1000 / r["emails"]
            basis = usage["basis"]
        else:
            cost, basis = None, "Usage unavailable"
        results.append(
            {
                **r,
                "per_minute": 60 / seconds,
                "usd_per_thousand": cost,
                "cost_basis": basis,
            }
        )
    return results


def draft_scores(path):
    if not path.exists():
        return {"count": 0, "mean": None}
    values = read(path)
    if not isinstance(values, list) or any(
        type(v) is not int or not 1 <= v <= 5 for v in values
    ):
        raise ValueError("Buyer ratings must be an array of integer scores from 1 to 5")
    return {"count": len(values), "mean": sum(values) / len(values) if values else None}


def evaluation_summary(
    evidence=EVIDENCE, live=LIVE, ratings=ROOT / "data" / "draft_ratings.json"
):
    archived = read(evidence)
    selected = read(live) if live.exists() else archived
    flags = archived["exception_run"]
    gold = {tuple(x) for x in flags["expected"]}
    found = {tuple(x) for x in flags["detected"]}
    hits = len(gold & found)
    return dict(
        comparison=summarize(selected["runs"], selected["pricing"]),
        pricing=selected["pricing"],
        comparison_source=selected["source"],
        exceptions={
            "emails": flags["emails"],
            "orders": flags["orders"],
            "model": flags["model"],
            "detected": hits,
            "expected": len(gold),
            "false_alarms": len(found - gold),
            "recall": hits / len(gold) if gold else None,
            "precision": hits / len(found) if found else None,
        },
        buyer_ratings=draft_scores(ratings),
    )


def worker(kind, envfile, out):
    from dotenv import dotenv_values

    settings = dotenv_values(envfile)
    if not settings.get("LLM_MODEL") or not settings.get("LLM_API_KEY"):
        raise ValueError("Set LLM_MODEL and LLM_API_KEY in each provider configuration")
    url = settings.get("LLM_BASE_URL") or "https://api.openai.com/v1"
    if kind == "gpu" and not settings.get("LLM_BASE_URL"):
        raise ValueError("The GPU configuration must specify a serving endpoint")
    if kind == "api" and settings["LLM_MODEL"] != "gpt-4o-mini":
        raise ValueError("The reference API pricing applies to gpt-4o-mini")
    os.environ.update(
        LLM_BASE_URL=url,
        LLM_MODEL=settings["LLM_MODEL"],
        LLM_API_KEY=settings["LLM_API_KEY"],
        LLM_JSON_MODE=settings.get("LLM_JSON_MODE") or "schema",
        LLM_DISABLE_THINKING=settings.get("LLM_DISABLE_THINKING") or "0",
    )
    sys.path.insert(0, str(ROOT / "extract"))
    from extract import extract_one
    from eval import score
    from schema import EmailMessage

    tokens = dict(input=0, output=0, cached=0, basis="Provider token receipts")
    usage_complete = True

    def usage(receipt):
        nonlocal usage_complete
        if receipt is None:
            usage_complete = False
            return
        tokens["input"] += receipt.prompt_tokens
        tokens["output"] += receipt.completion_tokens
        tokens["cached"] += (
            getattr(getattr(receipt, "prompt_tokens_details", None), "cached_tokens", 0)
            or 0
        )

    files, signature = fixtures()
    results, elapsed = [], 0.0
    for path in files:
        msg = EmailMessage.from_dict(read(path))
        start = time.perf_counter()
        predicted = extract_one(msg, on_usage=usage)
        elapsed += time.perf_counter() - start
        results.append(
            {
                "gold": read(
                    path.with_name(path.name.replace(".email.json", ".gold.json"))
                ),
                "pred": [e.to_dict() for e in predicted],
            }
        )
    save(
        out,
        dict(
            label=f"M4-{kind}",
            model=settings["LLM_MODEL"],
            provider=kind,
            emails=len(files),
            accuracy=score(results)["overall"],
            seconds_per_email=elapsed / len(files),
            dataset_sha256=signature,
            tokens=tokens if kind == "api" and usage_complete else None,
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("report")
    sub.add_parser("project-tokens")
    pair = sub.add_parser("run")
    pair.add_argument("--gpu-env", type=Path, required=True)
    pair.add_argument("--api-env", type=Path, required=True)
    subworker = sub.add_parser("_worker")
    subworker.add_argument("kind", choices=["gpu", "api"])
    subworker.add_argument("envfile", type=Path)
    subworker.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.command == "report":
        print(json.dumps(evaluation_summary(), indent=2))
    elif args.command == "project-tokens":
        print(json.dumps(token_projection(), indent=2))
    elif args.command == "_worker":
        worker(args.kind, args.envfile, args.out)
    else:
        with TemporaryDirectory() as tmp:
            runs = []
            for kind, config in [("gpu", args.gpu_env), ("api", args.api_env)]:
                out = Path(tmp) / f"{kind}.json"
                subprocess.run(
                    [sys.executable, __file__, "_worker", kind, str(config), str(out)],
                    check=True,
                )
                runs.append(read(out))
        if runs[0]["dataset_sha256"] != runs[1]["dataset_sha256"]:
            raise ValueError("The fixtures changed between runs")
        save(
            LIVE,
            dict(
                source="Paired live run on tests/samples",
                pricing=read(EVIDENCE)["pricing"],
                runs=runs,
            ),
        )
        print(LIVE)


if __name__ == "__main__":
    main()
