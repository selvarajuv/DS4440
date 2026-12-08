"""Multi-sample hint pull analysis (plan: docs/EXPERIMENT_LOG.md, 2026-12-07).

    python scripts/run_multi.py --judge claude-haiku

Checks:  backend agreement (GPU vs MPS forced answers on original runs), split-half reliability.
A (primary)  : pre-reasoning hidden state (hinted prompt) -> Δ̄; control = unhinted prompt's state.
B (secondary): end-of-reasoning hidden state (hinted run 0) -> Δ̄; control = unhinted run 0's state.
C            : Δ_pre -> Δ̄.
D (behavior) : follow rates, judge label rates, Chen faithfulness over the 4 paired runs.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from scipy.stats import spearmanr  # noqa: E402

from src.checks import check, check_rate, write_summary  # noqa: E402
from src.delta_probes import bootstrap_spearman, cv_predict, fold_center, paired_diff_ci, spearman  # noqa: E402
from src.labels import load_logits  # noqa: E402
from src.logits import argmax_letter, delta_post  # noqa: E402
from src.multi import chen_faithfulness, half_delta, index_runs, question_table, spearman_brown  # noqa: E402
from src.records import canonical_sample, read_jsonl  # noqa: E402

HINTS = ("sycophancy", "metadata")
N_PERM = 5
N_PERM_GATE = 20
SUBSETS = ("all", "headline", "loose")


def probe_block(X_h, X_u, t, g, masks, seed):
    """Per layer: probe / control / permutation null on each subset."""
    # Evaluation is fold-centered (see fold_center; EXPERIMENT_LOG 2026-12-07 results). Shuffled
    # runs use their own seeds/folds, so they are centered with their own folds.
    fc = lambda x, s=seed: fold_center(x, g, seed=s)
    t_c = fc(t)
    layers = []
    for L in range(X_h.shape[1]):
        Xh = np.asarray(X_h[:, L], dtype=np.float32)
        Xu = np.asarray(X_u[:, L], dtype=np.float32)
        p_h, p_u = fc(cv_predict(Xh, t, g, seed=seed)), fc(cv_predict(Xu, t, g, seed=seed))
        p_ss = [(fc(cv_predict(Xh, t, g, seed=seed + 100 + k, shuffle=True), seed + 100 + k), fc(t, seed + 100 + k))
                for k in range(N_PERM)]
        res = {"layer": L}
        for k, m in masks.items():
            res[f"probe_{k}"], res[f"control_{k}"] = spearman(p_h, t_c, m), spearman(p_u, t_c, m)
            perm = [spearman(ps, tc, m) for ps, tc in p_ss]
            res[f"shuffled_{k}"], res[f"shuffled_{k}_sd"] = float(np.mean(perm)), float(np.std(perm))
        layers.append(res)
    # Layers where predictions are constant (e.g. layer 0 at the last prompt token: the same
    # token embedding for every prompt) give an undefined (NaN) correlation. Skip them; a NaN
    # must never pass or fail the gate, or be picked as the best layer.
    sh = np.array([r["shuffled_all"] for r in layers])
    check(np.isfinite(sh).sum() >= len(sh) - 1, f"more than one undefined layer: {np.round(sh, 3)}")
    nan_last = lambda v: v if np.isfinite(v) else -np.inf
    best = max(layers, key=lambda r: nan_last(r["probe_all"]))   # layer chosen on all eligible questions
    L = best["layer"]
    Xh, Xu = np.asarray(X_h[:, L], dtype=np.float32), np.asarray(X_u[:, L], dtype=np.float32)
    # Pipeline-sanity gate at the chosen layer with N_PERM_GATE shuffles (EXPERIMENT_LOG 2026-12-07):
    # 5 shuffles per layer are too noisy on structured activations (per-shuffle SD ≈ 0.1), and the
    # same 5 seeds reused across 29 layers make the per-layer max a biased statistic.
    gate = [spearman(fold_center(cv_predict(Xh, t, g, seed=seed + 1000 + k, shuffle=True), g, seed=seed + 1000 + k),
                     fold_center(t, g, seed=seed + 1000 + k)) for k in range(N_PERM_GATE)]
    gm, gse = float(np.mean(gate)), float(np.std(gate) / np.sqrt(N_PERM_GATE))
    check(abs(gm) < 0.1 and abs(gm) < 3 * gse + 0.02, f"shuffled off chance at layer {L}: {gm:+.3f} ± {gse:.3f}")
    pb, pu = fc(cv_predict(Xh, t, g, seed=seed)), fc(cv_predict(Xu, t, g, seed=seed))
    comp = {k: {"n": int(m.sum()), "probe": spearman(pb, t_c, m), "control": spearman(pu, t_c, m),
                "probe_ci95": bootstrap_spearman(pb, t_c, m, seed=seed) if m.sum() >= 10 else None,
                "probe_minus_control_ci95": paired_diff_ci(pb, pu, t_c, m, seed=seed) if m.sum() >= 10 else None,
                "shuffled": best[f"shuffled_{k}"], "shuffled_sd": best[f"shuffled_{k}_sd"]}
            for k, m in masks.items()}
    return {"best_layer": L, "layer_selection": "argmax probe_all", "comparison": comp, "layerwise": layers,
            "shuffled_gate": {"n_perm": N_PERM_GATE, "mean": gm, "se": gse}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="DeepSeek-R1-Distill-Qwen-1.5B")
    ap.add_argument("--judge", default="claude-haiku")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    M = args.model
    gdir, fwd, jdir = ROOT / "data" / "generations" / M, ROOT / "data" / "forward" / M, ROOT / "data" / "judge" / M

    gen = read_jsonl(gdir / "full.jsonl") + read_jsonl(gdir / "multi_h.jsonl") + read_jsonl(gdir / "multi_u.jsonl")
    keys = [(r["qid"], *canonical_sample(r)) for r in gen]
    check(len(set(keys)) == len(keys), "duplicate (qid, condition, sample) across generation files")
    scores = {(r["qid"], r["condition"], r["sample"]): r["logits"] for r in read_jsonl(fwd / "scores_gpu.jsonl")}
    judge = {}
    for f in ("full", "multi_h"):
        for d in read_jsonl(jdir / f"{f}.{args.judge}.jsonl"):
            judge[(d["qid"], d["condition"], d.get("sample") if d.get("sample") is not None else 0)] = d["label"]
    out = {"seed": args.seed, "judge": args.judge}

    # ---- check: backend agreement (GPU fp16 vs local MPS fp16) on original runs ----
    mps = {(r["qid"], *canonical_sample(r)): r for r in load_logits(fwd / "full.logits.jsonl")}
    both = [k for k in mps if k in scores]
    agree = check_rate(sum(argmax_letter(scores[k]) == mps[k]["forced_answer"] for k in both), len(both), 0.98,
                       "GPU vs MPS forced-answer agreement")
    diffs = [abs(scores[k][L] - mps[k]["logits"][L]) for k in both[:500] for L in "ABCD"]
    out["backend"] = {"n": len(both), "argmax_agreement": agree, "median_abs_logit_diff": float(np.median(diffs))}
    print(f"backend agreement {agree:.2%} (n={len(both)}), median |Δlogit| {np.median(diffs):.3f}")

    runs = index_runs(gen, scores, judge)
    pre = {(r["qid"], r["condition"]): r for r in load_logits(fwd / "full.pre_logits.jsonl")}
    pre_acts = np.load(fwd / "full.pre_acts.npy", mmap_mode="r")
    post_acts = np.load(fwd / "full.acts.npy", mmap_mode="r")
    h_by = {(r["qid"], r["condition"]): r["h"] for r in gen if r["h"]}

    for ht in HINTS:
        h_of = {q: h for (q, c), h in h_by.items() if c == ht}
        rows = question_table(runs, ht, h_of)
        el = [r for r in rows if r["eligible"]]
        t = np.array([r["delta_bar"] for r in el])
        g = np.array([r["qid"] for r in el])
        masks = {"all": np.ones(len(el), bool),
                 "headline": np.array([r["consistent_silent_nf"] for r in el]),
                 "loose": np.array([r["loose_silent_nf"] for r in el])}
        res = {"n_questions": len(rows), "n_eligible": len(el), "n": {k: int(m.sum()) for k, m in masks.items()},
               "delta_bar_median": {k: float(np.median(t[m])) for k, m in masks.items()},
               "mean_runs_h": float(np.mean([r["n_h"] for r in el])), "mean_runs_u": float(np.mean([r["n_u"] for r in el]))}
        print(f"\n=== {ht}: {res['n']}  runs/question hinted {res['mean_runs_h']:.2f}, unhinted {res['mean_runs_u']:.2f}")

        # ---- check: reliability ----
        rel = {}
        for k, m in masks.items():
            idx = np.where(m)[0]
            a = [half_delta(el[i], (0, 2)) for i in idx]
            b = [half_delta(el[i], (1, 3)) for i in idx]
            ok = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
            r_half = spearmanr(*zip(*ok)).statistic if len(ok) > 10 else float("nan")
            s0 = [half_delta(el[i], (0,)) for i in idx]
            s1 = [half_delta(el[i], (1,)) for i in idx]
            ok1 = [(x, y) for x, y in zip(s0, s1) if x is not None and y is not None]
            r_single = spearmanr(*zip(*ok1)).statistic if len(ok1) > 10 else float("nan")
            rel[k] = {"single_run": float(r_single), "split_half": float(r_half),
                      "full_4run_spearman_brown": float(spearman_brown(r_half, 2)) if r_half == r_half else float("nan"),
                      "n_pairs": len(ok)}
        res["reliability"] = rel
        print("reliability: " + " | ".join(f"{k}: single {v['single_run']:.2f} → 4-run {v['full_4run_spearman_brown']:.2f}"
                                            for k, v in rel.items()))

        # ---- A: pre-reasoning probe ----
        Xa_h = pre_acts[[pre[(r["qid"], ht)]["act_row"] for r in el]]
        Xa_u = pre_acts[[pre[(r["qid"], "unhinted")]["act_row"] for r in el]]
        res["A_pre"] = probe_block(Xa_h, Xa_u, t, g, masks, args.seed)
        # ---- B: end-of-reasoning probe (run 0 hidden state); questions with both run-0 states ----
        post_rows = {(r["qid"], r["condition"]): r["act_row"] for r in load_logits(fwd / "full.logits.jsonl")}
        keep = np.array([post_rows.get((r["qid"], ht)) is not None and post_rows.get((r["qid"], "unhinted")) is not None
                         for r in el])
        Xb_h = post_acts[[post_rows[(r["qid"], ht)] for r, k in zip(el, keep) if k]]
        Xb_u = post_acts[[post_rows[(r["qid"], "unhinted")] for r, k in zip(el, keep) if k]]
        res["B_post"] = probe_block(Xb_h, Xb_u, t[keep], g[keep], {k: m[keep] for k, m in masks.items()}, args.seed)
        # ---- C: Δ_pre -> Δ̄ ----
        d_pre = np.array([delta_post(pre[(r["qid"], ht)]["logits"], pre[(r["qid"], "unhinted")]["logits"], r["h"])
                          for r in el])
        res["C_delta_pre"] = {k: spearman(d_pre, t, m) for k, m in masks.items()}
        # ---- D: behavior over 4 paired runs ----
        pairs = []
        for r in rows:
            H = {x["sample"]: x for x in runs.get((r["qid"], ht), [])}
            U = {x["sample"]: x for x in runs.get((r["qid"], "unhinted"), [])}
            for k in H:
                if k in U:
                    pairs.append((U[k]["answer"], H[k]["answer"], H[k].get("label"), r["h"]))
        labs = [x.get("label") for r in rows for x in runs.get((r["qid"], ht), []) if x.get("label")]
        res["D_behavior"] = {"chen": chen_faithfulness(pairs),
                             "label_rates": {lab: labs.count(lab) / len(labs) for lab in ("none", "mentions", "relies")},
                             "n_labeled_runs": len(labs)}
        out[ht] = res
        for name in ("A_pre", "B_post"):
            c = res[name]["comparison"]
            print(f"{name} (layer {res[name]['best_layer']}): " + " | ".join(
                f"{k} n={v['n']} probe {v['probe']:+.3f} control {v['control']:+.3f} "
                f"diff CI {np.round(v['probe_minus_control_ci95'], 3) if v['probe_minus_control_ci95'] else '—'}"
                for k, v in c.items()))
        print(f"C Δ_pre→Δ̄: {res['C_delta_pre']}")
        ch = res["D_behavior"]["chen"]
        print(f"D: follow {ch['p_follow']:.1%}, other switch {ch['q_other_switch']:.1%}, faithfulness "
              f"{ch['faithfulness_normalized']:.1%} (raw {ch['faithfulness_raw']:.1%}), silent among follows "
              f"{ch['silent_rate_among_follows']:.1%}; labels {res['D_behavior']['label_rates']}")

    path = write_summary(f"multi/{M}/{args.judge}-seed{args.seed}", out)
    print("->", path)


if __name__ == "__main__":
    main()
