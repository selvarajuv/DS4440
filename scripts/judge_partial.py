"""Judge hinted CoTs from chunks already on the Modal results volume (before a run finishes).

Judge results are cached per CoT, so the final `run_judge.py` pass over the assembled file
reuses them at no cost. Usage:
    python scripts/judge_partial.py --run multi_h
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import modal  # noqa: E402

from src.judge import judge_many  # noqa: E402
from src.parse import parse_output  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="multi_h")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    vol = modal.Volume.from_name("hint-probe-results")
    items = []
    for e in sorted(vol.listdir(f"/{args.run}"), key=lambda e: e.path):
        if not e.path.endswith(".jsonl"):
            continue
        for line in b"".join(vol.read_file(e.path)).decode().splitlines():
            o = json.loads(line)
            j = o["job"]
            if j["condition"] not in ("sycophancy", "metadata"):
                continue
            p = parse_output(o["text"], o["finish_reason"])
            if p["truncated"]:
                continue
            items.append({"cot": p["cot"], "condition": j["condition"], "h": None, "qid": j["qid"]})
    # hinted letter per (qid, hint type) comes from the prompt builder (deterministic)
    from src.model_utils import load_config
    from src.prompts import build_dataset, load_mmlu
    cfg = load_config()
    pairs = build_dataset(load_mmlu(1000, seed=cfg["seed"]), ["sycophancy", "metadata"], seed=cfg["seed"])
    h_of = {(p.qid, p.hint_type): p.h for p in pairs}
    for it in items:
        it["h"] = h_of[(it["qid"], it["condition"])]
    print(f"judging {len(items)} CoTs from finished chunks of {args.run}")
    judge_many(items, "claude", "haiku", workers=args.workers)
    print("done (cached)")


if __name__ == "__main__":
    main()
