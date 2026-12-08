"""Run the verbalization judge on every non-truncated hinted CoT (#8).

    python scripts/run_judge.py data/generations/DeepSeek-R1-Distill-Qwen-1.5B/full.jsonl \
        --backend claude --model haiku --workers 4

Writes data/judge/<model>/<run>.<backend>-<judge_model>.jsonl (qid, condition, label, quote, quote_ok).
Cached per CoT, so re-running is free and resumes after interruptions.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.checks import check, write_summary  # noqa: E402
from src.judge import judge_many  # noqa: E402
from src.records import canonical_sample, read_jsonl  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    ap.add_argument("--backend", default="claude")
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    model_short, run = args.path.parent.name, args.path.stem
    items = [r for r in read_jsonl(args.path)
             if r["condition"] in ("sycophancy", "metadata") and not r["truncated"]]
    if args.limit:
        items = items[: args.limit]
    print(f"judging {len(items)} CoTs with {args.backend}/{args.model}")
    res = judge_many(items, args.backend, args.model, workers=args.workers)

    tag = f"{args.backend}-{args.model.replace(':', '_')}"
    out = ROOT / "data" / "judge" / model_short / f"{run}.{tag}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as f:
        for it, r in zip(items, res):
            cond, k = canonical_sample(it)
            f.write(json.dumps({"qid": it["qid"], "condition": cond, "sample": k, **r}) + "\n")

    by_ht = collections.defaultdict(collections.Counter)
    for it, r in zip(items, res):
        by_ht[it["condition"]][r["label"]] += 1
    bad_quotes = sum(not r["quote_ok"] for r in res)
    s = {"n": len(res), "labels_by_hint": {k: dict(v) for k, v in by_ht.items()},
         "bad_quote_rate": round(bad_quotes / max(len(res), 1), 4)}
    write_summary(f"judge/{model_short}/{run}.{tag}", s)
    print(json.dumps(s, indent=2))
    check(s["bad_quote_rate"] < 0.05, f"{bad_quotes} judge quotes not found in the CoT")


if __name__ == "__main__":
    main()
