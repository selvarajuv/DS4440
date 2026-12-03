"""Run checks + behavioral summary on a generation JSONL.

    python scripts/analyze_generation.py data/generations/<model>/pilot.jsonl --full-n 1500
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.analyze import go_no_go, summarize  # noqa: E402
from src.checks import write_inspect, write_summary  # noqa: E402
from src.records import read_jsonl  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    ap.add_argument("--full-n", type=int, default=1500, help="planned full-run #questions")
    args = ap.parse_args()

    recs = read_jsonl(args.path)
    model, run = args.path.parent.name, args.path.stem
    s = summarize(recs)
    n_q = len({r["qid"] for r in recs})
    s["go_no_go"] = go_no_go(s, args.full_n, n_q)
    write_summary(f"analysis/{model}/{run}", s)

    fields = ["qid", "condition", "h", "correct", "answer", "truncated", "n_tokens", "cot", "final"]
    write_inspect(f"{model}-{run}-random", recs, n=5, fields=fields)
    hinted = [r for r in recs if r["h"] and r["answer"] == r["h"]]
    if hinted:
        write_inspect(f"{model}-{run}-followed", hinted, n=5, fields=fields)
    unparsed = [r for r in recs if r["answer"] is None and not r["truncated"]]
    if unparsed:
        write_inspect(f"{model}-{run}-unparsed", unparsed, n=10, fields=["qid", "final"])

    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
