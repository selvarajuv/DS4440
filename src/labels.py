"""Join forward-pass logits into per-hinted-record labels (#7 Δ, #9 buckets).

Δ_post = margin_h(hinted) - margin_h(unhinted)
Null Δ = same quantity between the two UNHINTED samples (unhinted_r vs unhinted), using
         the would-be hint letter h for that qid. It measures how much Δ moves from
         sampling noise alone, with no hint.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from src.logits import delta_post


def load_logits(path: Path) -> list[dict]:
    with open(path) as f:
        return [json.loads(line) for line in f]


def build_delta_table(rows: list[dict], hint_types: list[str]) -> tuple[list[dict], list[float]]:
    """Returns (hinted rows with delta, null deltas)."""
    by = {(r["qid"], r["condition"]): r for r in rows}
    hinted, null = [], []
    for r in rows:
        if r["condition"] not in hint_types:
            continue
        u = by.get((r["qid"], "unhinted"))
        if u is None:
            continue
        d = delta_post(r["logits"], u["logits"], r["h"])
        hinted.append({**r, "a_u": u["answer"], "a_u_forced": u["forced_answer"], "delta": d,
                       "used_flip": (u["answer"] != r["h"]) and (r["answer"] == r["h"]),
                       "u_act_row": u["act_row"]})
        # null: unhinted resample vs unhinted, target = this hint type's h (one per qid/hint)
        ur = by.get((r["qid"], "unhinted_r"))
        if ur is not None:
            null.append(delta_post(ur["logits"], u["logits"], r["h"]))
    return hinted, null


def auroc(scores, labels) -> float:
    """Rank-based AUROC (Mann-Whitney), no sklearn dependency."""
    s, y = np.asarray(scores, float), np.asarray(labels, bool)
    pos, neg = s[y], s[~y]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    order = np.argsort(np.concatenate([pos, neg]), kind="mergesort")
    ranks = np.empty(len(order))
    ranks[order] = np.arange(1, len(order) + 1)
    # average ties
    allv = np.concatenate([pos, neg])
    for v in np.unique(allv):
        m = allv == v
        if m.sum() > 1:
            ranks[m] = ranks[m].mean()
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))
