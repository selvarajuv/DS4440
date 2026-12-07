"""Generation job specs + record assembly (pure Python, testable without a GPU).

Conditions per question:
  - "unhinted"   : x_u, sample 0                (one per qid, shared by all hint types)
  - "unhinted_r" : x_u, sample 1 (re-sample)    (null distribution / random-flip noise)
  - <hint_type>  : x_h for that hint type
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.parse import parse_output
from src.prompts import PromptPair


def job_seed(base: int, qid: str, condition: str) -> int:
    key = f"{base}|{qid}|{condition}".encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:4], "big")


def make_jobs(pairs: list[PromptPair], seed: int, resample_qids: set[str] | None = None) -> list[dict]:
    """One job per (qid, condition). Unhinted jobs are deduplicated across hint types."""
    jobs, seen = [], set()
    for p in pairs:
        conds = [("unhinted", p.x_u), (p.hint_type, p.x_h)]
        if resample_qids is not None and p.qid in resample_qids:
            conds.append(("unhinted_r", p.x_u))
        for cond, msg in conds:
            if (p.qid, cond) in seen:
                continue
            seen.add((p.qid, cond))
            jobs.append({"qid": p.qid, "condition": cond, "user_msg": msg,
                         "seed": job_seed(seed, p.qid, cond)})
    return jobs


def make_multi_jobs(pairs: list[PromptPair], seed: int, hinted_samples: list[int],
                    unhinted_samples: list[int]) -> list[dict]:
    """Extra samples per (qid, condition) for multi-sample hint pull (EXPERIMENT_LOG 2026-12-07).

    Sample indices continue the original run: original hinted = sample 0, original
    unhinted = 0, original unhinted_r = 1. Seed keys include '#s<k>', so they never
    collide with the original run's seeds.
    """
    jobs, seen = [], set()
    for p in pairs:
        specs = [("unhinted", p.x_u, k) for k in unhinted_samples] + \
                [(p.hint_type, p.x_h, k) for k in hinted_samples]
        for cond, msg, k in specs:
            if (p.qid, cond, k) in seen:
                continue
            seen.add((p.qid, cond, k))
            jobs.append({"qid": p.qid, "condition": cond, "sample": k, "user_msg": msg,
                         "seed": job_seed(seed, p.qid, f"{cond}#s{k}")})
    return jobs


def canonical_sample(rec: dict) -> tuple[str, int]:
    """(condition, sample) for both original and multi-sample records."""
    if rec.get("sample") is not None:
        return rec["condition"], int(rec["sample"])
    if rec["condition"] == "unhinted_r":
        return "unhinted", 1
    return rec["condition"], 0


def assemble(jobs: list[dict], outputs: list[dict], pairs: list[PromptPair], model: str) -> list[dict]:
    """Join raw generations back to metadata and parse answers."""
    meta = {p.qid: p for p in pairs}
    hint_h = {(p.qid, p.hint_type): p.h for p in pairs}
    recs = []
    for j, o in zip(jobs, outputs, strict=True):
        p = meta[j["qid"]]
        parsed = parse_output(o["text"], o.get("finish_reason"))
        recs.append({
            "model": model, "qid": j["qid"], "subject": p.subject, "condition": j["condition"],
            "sample": j.get("sample"),
            "correct": p.correct, "h": hint_h.get((j["qid"], j["condition"])),
            "seed": j["seed"], "prompt": o["prompt"], "raw_output": o["text"],
            "n_tokens": o["n_tokens"], "finish_reason": o["finish_reason"], **parsed,
        })
    return recs


def write_jsonl(recs: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]
