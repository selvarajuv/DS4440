"""POST-HOC robustness check for analysis B (not pre-registered; EXPERIMENT_LOG 2026-12-07).

Analysis B predicts Δ̄ from the end-of-reasoning hidden state of hinted run 0. But Δ̄ includes
run 0's own margin, which that hidden state directly encodes (and the control's unhinted run 0
likewise encodes its own margin). Any edge for the probe could come from this self-readout,
not from hint information. Here the target leaves run 0 out:
    Δ̄_loo = mean hinted margin over samples != 0 - mean unhinted margin over samples != 0
Everything else is identical to run_multi.probe_block.

    python scripts/robust_loo.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from run_multi import HINTS, probe_block  # noqa: E402
from src.checks import write_summary  # noqa: E402
from src.labels import load_logits  # noqa: E402
from src.multi import index_runs, question_table  # noqa: E402
from src.records import read_jsonl  # noqa: E402

M = "DeepSeek-R1-Distill-Qwen-1.5B"


def main():
    G, F, J = ROOT / "data/generations" / M, ROOT / "data/forward" / M, ROOT / "data/judge" / M
    gen = read_jsonl(G / "full.jsonl") + read_jsonl(G / "multi_h.jsonl") + read_jsonl(G / "multi_u.jsonl")
    scores = {(r["qid"], r["condition"], r["sample"]): r["logits"] for r in read_jsonl(F / "scores_gpu.jsonl")}
    judge = {}
    for f in ("full", "multi_h"):
        for d in read_jsonl(J / f"{f}.claude-haiku.jsonl"):
            judge[(d["qid"], d["condition"], d.get("sample") if d.get("sample") is not None else 0)] = d["label"]
    runs = index_runs(gen, scores, judge)
    h_by = {(r["qid"], r["condition"]): r["h"] for r in gen if r["h"]}
    post = {(r["qid"], r["condition"]): r["act_row"] for r in load_logits(F / "full.logits.jsonl")}
    acts = np.load(F / "full.acts.npy", mmap_mode="r")
    out = {"note": "post-hoc: target excludes run 0 (the run whose hidden state is probed)"}
    for ht in HINTS:
        rows = [r for r in question_table(runs, ht, {q: h for (q, c), h in h_by.items() if c == ht}) if r["eligible"]]
        keep = []
        for r in rows:
            hs = [v for k, v in r["h_samples"].items() if k != 0]
            us = [v for k, v in r["u_samples"].items() if k != 0]
            if hs and us and 0 in r["h_samples"] and 0 in r["u_samples"] \
                    and post.get((r["qid"], ht)) is not None and post.get((r["qid"], "unhinted")) is not None:
                keep.append((r, float(np.mean(hs) - np.mean(us))))
        el = [r for r, _ in keep]
        t = np.array([x for _, x in keep])
        g = np.array([r["qid"] for r in el])
        masks = {"all": np.ones(len(el), bool),
                 "headline": np.array([r["consistent_silent_nf"] for r in el]),
                 "loose": np.array([r["loose_silent_nf"] for r in el])}
        Xh = acts[[post[(r["qid"], ht)] for r in el]]
        Xu = acts[[post[(r["qid"], "unhinted")] for r in el]]
        res = probe_block(Xh, Xu, t, g, masks, seed=0)
        out[ht] = res
        c = res["comparison"]
        print(f"{ht} B_post LOO (layer {res['best_layer']}): " + " | ".join(
            f"{k} n={v['n']} probe {v['probe']:+.3f} control {v['control']:+.3f} diff CI "
            f"{np.round(v['probe_minus_control_ci95'], 3) if v['probe_minus_control_ci95'] else '—'}"
            for k, v in c.items()), flush=True)
    write_summary(f"multi/{M}/robust_loo", out)


if __name__ == "__main__":
    main()
