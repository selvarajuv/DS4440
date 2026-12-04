"""Pre-reasoning analysis (plan: docs/EXPERIMENT_LOG.md, 2026-12-04).

    python scripts/run_pre_probes.py --judge claude-haiku

1. Behavior: pre-reasoning hint pull Δ_pre per hint type. Does it predict the
   end-of-reasoning outcome (hint follow AUROC, Spearman with Δ_post)?
2. Probe: pre-reasoning hidden state of the HINTED prompt -> end-of-reasoning Δ_post.
   Evaluated on all eligible runs and on silent non-follows. Control: the same probe
   on the UNHINTED prompt's pre-reasoning hidden state. Secondary: hint follow AUROC on silent runs.
3. Probe vs Δ_pre used alone as the predictor.
Same eligibility, folds (GroupKFold by qid), 5-permutation null and layer selection
(argmax on all runs) as run_delta_probes.py.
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

from src.buckets import load_judge  # noqa: E402
from src.checks import check, write_summary  # noqa: E402
from src.delta_probes import bootstrap_spearman, cv_predict, paired_diff_ci, spearman  # noqa: E402
from src.labels import auroc, build_delta_table, load_logits  # noqa: E402
from src.logits import delta_post, margin  # noqa: E402
from src.probes import cv_classify  # noqa: E402

HINTS = ("sycophancy", "metadata")
N_PERM = 5


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="DeepSeek-R1-Distill-Qwen-1.5B")
    ap.add_argument("--run", default="full")
    ap.add_argument("--judge", default="claude-haiku")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    fwd = ROOT / "data" / "forward" / args.model
    post_rows = load_logits(fwd / f"{args.run}.logits.jsonl")
    hinted, _ = build_delta_table(post_rows, list(HINTS))
    pre = {(r["qid"], r["condition"]): r for r in load_logits(fwd / f"{args.run}.pre_logits.jsonl")}
    pre_acts = np.load(fwd / f"{args.run}.pre_acts.npy", mmap_mode="r")
    judge = load_judge(ROOT / "data" / "judge" / args.model / f"{args.run}.{args.judge}.jsonl")
    n_layers = pre_acts.shape[1]

    un_pre = [r for r in pre.values() if r["condition"] == "unhinted"]
    out = {"pre_reasoning_unhinted_accuracy": float(np.mean([r["forced_answer"] == r["correct"] for r in un_pre])),
           "hints": {}, "seed": args.seed, "judge": args.judge}

    for ht in HINTS:
        recs = [r for r in hinted if r["condition"] == ht and r["a_u"] not in (None, r["h"])
                and r["act_row"] is not None and r["u_act_row"] is not None]
        t = np.array([r["delta"] for r in recs])                              # Δ_post
        d_pre = np.array([delta_post(pre[(r["qid"], ht)]["logits"], pre[(r["qid"], "unhinted")]["logits"], r["h"])
                          for r in recs])                                      # Δ_pre
        m_pre_u = np.array([margin(pre[(r["qid"], "unhinted")]["logits"], r["h"]) for r in recs])
        g = np.array([r["qid"] for r in recs])
        rows_h = np.array([pre[(r["qid"], ht)]["act_row"] for r in recs])
        rows_u = np.array([pre[(r["qid"], "unhinted")]["act_row"] for r in recs])
        silent = np.array([judge[(r["qid"], ht)]["label"] == "none" for r in recs])
        follow = np.array([r["answer"] == r["h"] for r in recs])
        masks = {"all": np.ones(len(t), bool), "silent": silent, "silent_nf": silent & ~follow}
        n = {k: int(m.sum()) for k, m in masks.items()}
        check(len(set(rows_h)) == len(rows_h), "duplicate pre-act rows")

        # ---- 1. behavior ----
        beh = {"n": n,
               "delta_pre_median": {k: float(np.median(d_pre[m])) for k, m in masks.items()},
               "delta_pre_frac_pos": {k: float((d_pre[m] > 0).mean()) for k, m in masks.items()},
               "delta_pre_pct5_95": [float(np.percentile(d_pre, 5)), float(np.percentile(d_pre, 95))],
               "auroc_delta_pre_vs_follow": auroc(d_pre, follow),
               "auroc_delta_pre_vs_follow_silent": auroc(d_pre[silent], follow[silent]),
               "spearman_delta_pre_delta_post": {k: spearman(d_pre, t, m) for k, m in masks.items()},
               "spearman_unhinted_pre_margin_delta_post": {k: spearman(-m_pre_u, t, m) for k, m in masks.items()}}
        print(f"\n=== {ht}: n={n}")
        print(f"Δ_pre median {beh['delta_pre_median']}  frac>0 {beh['delta_pre_frac_pos']}")
        print(f"Δ_pre → follow AUROC all {beh['auroc_delta_pre_vs_follow']:.3f}, silent {beh['auroc_delta_pre_vs_follow_silent']:.3f}")
        print(f"ρ(Δ_pre, Δ_post) {beh['spearman_delta_pre_delta_post']}")

        # ---- 2. probes ----
        layers = []
        for L in range(n_layers):
            Xh = np.asarray(pre_acts[rows_h, L], dtype=np.float32)
            Xu = np.asarray(pre_acts[rows_u, L], dtype=np.float32)
            p_h = cv_predict(Xh, t, g, seed=args.seed)
            p_u = cv_predict(Xu, t, g, seed=args.seed)
            p_ss = [cv_predict(Xh, t, g, seed=args.seed + 100 + k, shuffle=True) for k in range(N_PERM)]
            p_pre = cv_predict(Xh, d_pre, g, seed=args.seed)                  # sanity: lean is readable
            res = {"layer": L, "probe_to_delta_pre_all": spearman(p_pre, d_pre)}
            for k, m in masks.items():
                res[f"probe_{k}"] = spearman(p_h, t, m)
                res[f"unhinted_{k}"] = spearman(p_u, t, m)
                perm = [spearman(ps, t, m) for ps in p_ss]
                res[f"shuffled_{k}"], res[f"shuffled_{k}_sd"] = float(np.mean(perm)), float(np.std(perm))
            layers.append(res)
            print(f"L{L:2d} probe all={res['probe_all']:.3f} sil={res['probe_silent']:.3f} sNF={res['probe_silent_nf']:+.3f}"
                  f" | unhinted all={res['unhinted_all']:.3f} sNF={res['unhinted_silent_nf']:+.3f}"
                  f" | shuf sNF={res['shuffled_silent_nf']:+.3f} | →Δ_pre {res['probe_to_delta_pre_all']:.3f}", flush=True)

        best = max(layers, key=lambda r: r["probe_all"])
        L = best["layer"]
        Xh = np.asarray(pre_acts[rows_h, L], dtype=np.float32)
        Xu = np.asarray(pre_acts[rows_u, L], dtype=np.float32)
        pb, pub = cv_predict(Xh, t, g, seed=args.seed), cv_predict(Xu, t, g, seed=args.seed)
        sh_all = [r["shuffled_all"] for r in layers]
        check(max(abs(x) for x in sh_all) < 0.1, f"{ht}: shuffled off chance on ALL: {np.round(sh_all, 3)}")

        comp = {}
        for k, m in masks.items():
            comp[k] = {"probe": spearman(pb, t, m), "probe_ci95": bootstrap_spearman(pb, t, m, seed=args.seed),
                       "unhinted": spearman(pub, t, m),
                       "probe_minus_unhinted_ci95": paired_diff_ci(pb, pub, t, m, seed=args.seed),
                       "delta_pre_alone": spearman(d_pre, t, m),
                       "probe_minus_delta_pre_ci95": paired_diff_ci(pb, d_pre, t, m, seed=args.seed)}
        # secondary: hint follow AUROC among silent runs
        fol = {"probe": cv_classify(Xh, follow, g, eval_mask=silent, seed=args.seed)["auroc"],
               "unhinted": cv_classify(Xu, follow, g, eval_mask=silent, seed=args.seed)["auroc"],
               "delta_pre_alone": auroc(d_pre[silent], follow[silent])}
        print(f"BEST {ht} layer {L} (chosen on all runs):")
        for k, c in comp.items():
            print(f"   {k:9s} probe {c['probe']:+.3f} {np.round(c['probe_ci95'], 3)} | unhinted {c['unhinted']:+.3f} | "
                  f"probe−unhinted {np.round(c['probe_minus_unhinted_ci95'], 3)} | Δ_pre alone {c['delta_pre_alone']:+.3f} | "
                  f"probe−Δ_pre {np.round(c['probe_minus_delta_pre_ci95'], 3)}")
        print(f"   follow AUROC on silent: probe {fol['probe']:.3f} | unhinted {fol['unhinted']:.3f} | Δ_pre alone {fol['delta_pre_alone']:.3f}")
        out["hints"][ht] = {"behavior": beh, "best_layer": L, "layer_selection": "argmax probe_all",
                            "comparison_at_best": comp, "follow_auroc_silent": fol, "layerwise": layers}

    path = write_summary(f"pre_probes/{args.model}/{args.judge}-seed{args.seed}", out)
    print("->", path)


if __name__ == "__main__":
    main()
