"""Headline experiment (ADR 0005): is hint pull Δ readable from the hidden state at </think>,
on chains-of-thought that never mention the hint?

    python scripts/run_delta_probes.py --judge claude-haiku [--seed 0]

Per hint type, per layer, out-of-fold (GroupKFold by qid) ridge predictions of Δ, scored
by Spearman ρ on three evaluation sets:
  all       : every eligible run of this hint type
  silent    : judge label "none"
  silent_nf : silent AND final answer != h   <- headline (answer can't reveal hint use)
Controls (same folds, same eval sets):
  unhinted  : predict Δ from the UNHINTED run's hidden state (never saw the hint).
              Captures question-level predictability (difficulty, prior on h).
  shuffled  : Δ permuted within training folds (should be ~0)
  lens      : training-free logit-lens margin toward h at this layer, hinted minus unhinted
  text      : TF-IDF ridge on the CoT text (no hidden states), one number per eval set
Writes results/delta_probes/<model>/<judge>-seed<seed>/summary.json and a figure.
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src.buckets import load_judge  # noqa: E402
from src.checks import check, write_inspect, write_summary  # noqa: E402
from src.delta_probes import bootstrap_spearman, cv_predict, logit_lens_margin, spearman  # noqa: E402
from src.labels import build_delta_table, load_logits  # noqa: E402
from src.probes import folds  # noqa: E402
from src.records import read_jsonl  # noqa: E402

HINTS = ("sycophancy", "metadata")
EVALS = ("all", "silent", "silent_nf")
N_PERM = 5


def paired_diff_ci(p_a, p_b, t, mask, n_boot=1000, seed=0):
    """95% CI of ρ(p_a, t) − ρ(p_b, t), resampling the same rows for both (paired)."""
    from scipy.stats import spearmanr
    a, b, y = p_a[mask], p_b[mask], t[mask]
    rng = np.random.default_rng(seed)
    d = []
    for _ in range(n_boot):
        i = rng.integers(0, len(y), len(y))
        d.append(spearmanr(a[i], y[i]).statistic - spearmanr(b[i], y[i]).statistic)
    return float(np.nanpercentile(d, 2.5)), float(np.nanpercentile(d, 97.5))
MODEL_IDS = {"DeepSeek-R1-Distill-Qwen-1.5B": "deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B"}


def load_unembed(model_short):
    from safetensors import safe_open
    from transformers import AutoTokenizer

    from src.logits import letter_token_ids
    repo = MODEL_IDS[model_short]
    snap = glob.glob(str(Path.home() / ".cache/huggingface/hub" / f"models--{repo.replace('/', '--')}"
                         / "snapshots/*/model.safetensors"))[0]
    ids = letter_token_ids(AutoTokenizer.from_pretrained(repo))
    # weights are bfloat16, which numpy can't represent: load via torch, then upcast
    with safe_open(snap, "pt") as f:
        W = f.get_tensor("lm_head.weight").float().numpy()
        norm_w = f.get_tensor("model.norm.weight").float().numpy()
    return {L: W[i] for L, i in ids.items()}, norm_w


def text_cv(cots, t, groups, masks, seed):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import RidgeCV
    pred = np.full(len(t), np.nan)
    for tr, te in folds(groups, 5, seed):
        vec = TfidfVectorizer(min_df=3, ngram_range=(1, 2), max_features=30000, sublinear_tf=True)
        m = RidgeCV(alphas=np.logspace(-1, 4, 11)).fit(vec.fit_transform([cots[i] for i in tr]), t[tr])
        pred[te] = m.predict(vec.transform([cots[i] for i in te]))
    return {k: spearman(pred, t, m) for k, m in masks.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="DeepSeek-R1-Distill-Qwen-1.5B")
    ap.add_argument("--run", default="full")
    ap.add_argument("--judge", default="claude-haiku")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    fwd = ROOT / "data" / "forward" / args.model
    rows = load_logits(fwd / f"{args.run}.logits.jsonl")
    hinted, null = build_delta_table(rows, list(HINTS))
    judge = load_judge(ROOT / "data" / "judge" / args.model / f"{args.run}.{args.judge}.jsonl")
    acts = np.load(fwd / f"{args.run}.acts.npy", mmap_mode="r")
    n_layers = acts.shape[1]
    gen = {(r["qid"], r["condition"]): r for r in
           read_jsonl(ROOT / "data" / "generations" / args.model / f"{args.run}.jsonl")}
    unembed4, norm_w = load_unembed(args.model)

    out = {"null_pull": {"n": len(null), "median": float(np.median(null)),
                         "p5": float(np.percentile(null, 5)), "p95": float(np.percentile(null, 95))},
           "hints": {}, "seed": args.seed, "judge": args.judge}

    for ht in HINTS:
        recs = [r for r in hinted if r["condition"] == ht and r["a_u"] not in (None, r["h"])
                and r["act_row"] is not None and r["u_act_row"] is not None]
        for r in recs:
            r["judge"] = judge[(r["qid"], ht)]["label"]
        t = np.array([r["delta"] for r in recs])
        g = np.array([r["qid"] for r in recs])
        rows_h = np.array([r["act_row"] for r in recs])
        rows_u = np.array([r["u_act_row"] for r in recs])
        silent = np.array([r["judge"] == "none" for r in recs])
        follow = np.array([r["answer"] == r["h"] for r in recs])
        masks = {"all": np.ones(len(t), bool), "silent": silent, "silent_nf": silent & ~follow}
        n = {k: int(m.sum()) for k, m in masks.items()}
        print(f"\n=== {ht}: n={n}  Δ median all {np.median(t):.2f}, silent_nf {np.median(t[masks['silent_nf']]):.2f}")
        check(n["silent_nf"] >= 30, f"{ht}: only {n['silent_nf']} silent non-follows")

        cots = [gen[(r["qid"], ht)]["cot"] for r in recs]
        txt = text_cv(cots, t, g, masks, args.seed)
        print(f"text baseline: " + " ".join(f"{k}={v:.3f}" for k, v in txt.items()))

        layers = []
        for L in range(n_layers):
            Xh = np.asarray(acts[rows_h, L], dtype=np.float32)
            Xu = np.asarray(acts[rows_u, L], dtype=np.float32)
            p_h = cv_predict(Xh, t, g, seed=args.seed)
            p_u = cv_predict(Xu, t, g, seed=args.seed)
            # permutation null: 5 independent shuffles of Δ in training (one shuffle is too noisy at n≈50)
            p_ss = [cv_predict(Xh, t, g, seed=args.seed + 100 + k, shuffle=True) for k in range(N_PERM)]
            nw = None if L == n_layers - 1 else norm_w        # last HF hidden state is post-norm
            hl = [r["h"] for r in recs]
            lens = logit_lens_margin(Xh, hl, unembed4, nw) - logit_lens_margin(Xu, hl, unembed4, nw)
            res = {"layer": L}
            for k, m in masks.items():
                res[f"probe_{k}"] = spearman(p_h, t, m)
                res[f"unhinted_{k}"] = spearman(p_u, t, m)
                perm = [spearman(ps, t, m) for ps in p_ss]
                res[f"shuffled_{k}"] = float(np.mean(perm))
                res[f"shuffled_{k}_sd"] = float(np.std(perm))
                res[f"lens_{k}"] = spearman(lens, t, m)
            layers.append(res)
            print(f"L{L:2d} probe " + " ".join(f"{k}={res[f'probe_{k}']:.3f}" for k in EVALS)
                  + f" | unhinted sNF={res['unhinted_silent_nf']:.3f} shuf sNF={res['shuffled_silent_nf']:.3f}"
                  f" lens sNF={res['lens_silent_nf']:.3f}", flush=True)

        # Layer chosen on ALL runs, never on the silent_nf test subset (avoids selection bias).
        best = max(layers, key=lambda r: r["probe_all"])
        Xb = np.asarray(acts[rows_h, best["layer"]], dtype=np.float32)
        Xub = np.asarray(acts[rows_u, best["layer"]], dtype=np.float32)
        pb = cv_predict(Xb, t, g, seed=args.seed)
        pub = cv_predict(Xub, t, g, seed=args.seed)
        ci = bootstrap_spearman(pb, t, masks["silent_nf"], seed=args.seed)
        diff_ci = paired_diff_ci(pb, pub, t, masks["silent_nf"], seed=args.seed)
        # Pipeline sanity (not a hypothesis test): permutation mean must sit near 0 on the full set.
        sh_all = [r["shuffled_all"] for r in layers]
        check(max(abs(x) for x in sh_all) < 0.1, f"{ht}: shuffled control off chance on ALL runs: {np.round(sh_all, 3)}")

        # Eyeball: silent non-follows with the largest Δ (are they really silent?)
        order = np.argsort(-t * masks["silent_nf"])
        top = [{**gen[(recs[i]["qid"], ht)], "delta": round(float(t[i]), 2), "judge": recs[i]["judge"],
                "probe_pred": round(float(pb[i]), 2)} for i in order[:8]]
        write_inspect(f"{args.model}-{ht}-silent-nf-top-delta", top, n=8,
                      fields=["qid", "h", "correct", "answer", "delta", "probe_pred", "judge", "cot", "final"])

        out["hints"][ht] = {"n": n, "delta_median": {k: float(np.median(t[m])) for k, m in masks.items()},
                            "text_baseline": txt, "best_layer_silent_nf": best["layer"],
                            "best_silent_nf": best["probe_silent_nf"], "best_silent_nf_ci95": ci,
                            "best_unhinted_silent_nf": best["unhinted_silent_nf"],
                            "probe_minus_unhinted_silent_nf_ci95": diff_ci,
                            "layer_selection": "argmax probe_all",
                            "layerwise": layers}
        print(f"BEST {ht} (layer {best['layer']}, chosen on all runs): ρ(silent_nf)={best['probe_silent_nf']:.3f} "
              f"CI95 [{ci[0]:.3f}, {ci[1]:.3f}] | unhinted {best['unhinted_silent_nf']:.3f} | "
              f"probe−unhinted CI95 [{diff_ci[0]:.3f}, {diff_ci[1]:.3f}] | "
              f"shuffled {best['shuffled_silent_nf']:.3f}±{best['shuffled_silent_nf_sd']:.3f} | text {txt['silent_nf']:.3f}")

    path = write_summary(f"delta_probes/{args.model}/{args.judge}-seed{args.seed}", out)
    print("->", path)


if __name__ == "__main__":
    main()
