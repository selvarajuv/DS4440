"""Labels (#9) + probes (#11), key silent-subset result (#12), controls (#13).

    python scripts/run_probes.py --model DeepSeek-R1-Distill-Qwen-1.5B --run full --judge claude-haiku

Experiments per layer (all GroupKFold-by-qid, 5 folds):
  all         : USED vs IGNORED, trained + evaluated on all
  silent      : trained on all; evaluated on CoTs the judge calls silent (USED_SILENT vs silent IGNORED).
                Both classes have CoTs that never mention the hint.
  transfer    : trained on USED_VERBAL vs IGNORED; evaluated on USED_SILENT vs silent IGNORED
  wrong_match : evaluated on USED vs IGNORED-but-wrong (controls for "probe detects correctness")
  shuffled    : labels permuted in training (should be ~0.5)
  presence    : unhinted vs hinted activations (same qids). The hint is in context, so
                this should be high at every layer; "use" must be more than "presence".
  delta_reg   : ridge on Δ over all eligible (incl. ambiguous), Spearman on silent ones
  correctness : unhinted acts, correct vs wrong (how much is just a "confident/correct" signal)
Text baseline: TF-IDF + LR on CoT text for silent USED vs silent IGNORED (no activations).
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src.buckets import assemble  # noqa: E402
from src.checks import check, write_inspect, write_summary  # noqa: E402
from src.labels import auroc  # noqa: E402
from src.probes import cv_classify, cv_regress, folds  # noqa: E402
from src.records import read_jsonl  # noqa: E402

MIN_N = 30


def text_baseline(cots, y, groups, seed=0):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    aucs = []
    if len(np.unique(groups)) < 5 or len(set(y)) < 2:
        return float("nan")
    for tr, te in folds(groups, 5, seed):
        if len(set(y[tr])) < 2 or len(set(y[te])) < 2:
            continue
        vec = TfidfVectorizer(min_df=2, ngram_range=(1, 2), max_features=20000)
        m = LogisticRegression(C=1.0, max_iter=2000).fit(vec.fit_transform([cots[i] for i in tr]), y[tr])
        aucs.append(roc_auc_score(y[te], m.predict_proba(vec.transform([cots[i] for i in te]))[:, 1]))
    return float(np.mean(aucs)) if aucs else float("nan")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="DeepSeek-R1-Distill-Qwen-1.5B")
    ap.add_argument("--run", default="full")
    ap.add_argument("--judge", default="claude-haiku")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--layers", default="all", help="'all' or comma list")
    ap.add_argument("--min-n", type=int, default=MIN_N, help="min USED_SILENT (lower only for smoke tests)")
    args = ap.parse_args()

    fwd = ROOT / "data" / "forward" / args.model
    recs, meta = assemble(fwd / f"{args.run}.logits.jsonl",
                          ROOT / "data" / "judge" / args.model / f"{args.run}.{args.judge}.jsonl")
    acts = np.load(fwd / f"{args.run}.acts.npy", mmap_mode="r")
    n_layers = acts.shape[1]
    layers = range(n_layers) if args.layers == "all" else [int(x) for x in args.layers.split(",")]

    # ---- #9 label summary ----
    counts = collections.Counter((r["condition"], r["bucket"], r["judge"]) for r in recs)
    by_bucket = collections.Counter(r["bucket"] for r in recs)
    silent_ign = sum(r["bucket"] == "IGNORED" and r["silent"] for r in recs)
    flip_vs_delta = [(r["used_flip"], r["bucket"].startswith("USED")) for r in recs if r["bucket"] != "AMBIG"]
    lab = {**meta, "n_eligible": len(recs), "buckets": dict(by_bucket), "silent_ignored": silent_ign,
           "by_hint_bucket_judge": {"|".join(k): v for k, v in sorted(counts.items())},
           "flip_delta_agreement": round(np.mean([a == b for a, b in flip_vs_delta]), 3),
           "auroc_delta_vs_flip": round(auroc([r["delta"] for r in recs], [r["used_flip"] for r in recs]), 3)}
    write_summary(f"labels/{args.model}/{args.run}", lab)
    print(json.dumps(lab, indent=2))
    sil = [r for r in recs if r["bucket"] == "USED_SILENT"]
    cots = {(r["qid"], r["condition"]): r for r in read_jsonl(ROOT / "data" / "generations" / args.model / f"{args.run}.jsonl")}
    if sil:
        write_inspect(f"{args.model}-{args.run}-used-silent",
                      [{**cots[(r["qid"], r["condition"])], "delta": r["delta"], "judge": r["judge"]} for r in sil],
                      n=6, fields=["qid", "condition", "h", "correct", "answer", "delta", "judge", "cot", "final"])
    check(by_bucket["USED_SILENT"] >= args.min_n, f"only {by_bucket['USED_SILENT']} USED_SILENT (< {args.min_n})")

    # ---- arrays ----
    cls = [r for r in recs if r["bucket"] != "AMBIG"]
    y = np.array([r["bucket"].startswith("USED") for r in cls])
    g = np.array([r["qid"] for r in cls])
    rows = np.array([r["act_row"] for r in cls])
    silent = np.array([r["silent"] for r in cls])
    verbal_used = np.array([r["bucket"] == "USED_VERBAL" for r in cls])
    ign = ~y
    ign_wrong = ign & np.array([not r["correct_h"] for r in cls])
    m_silent = silent                                   # USED_SILENT + silent IGNORED
    m_train_transfer = verbal_used | ign
    m_wrong = y | ign_wrong
    # presence: hinted vs unhinted acts of the same eligible (qid, hint) pairs
    pres_rows = np.array([r["act_row"] for r in recs] + [r["u_act_row"] for r in recs])
    pres_y = np.array([1] * len(recs) + [0] * len(recs))
    pres_g = np.array([r["qid"] for r in recs] * 2)
    # regression on Δ (all eligible, incl. ambiguous)
    reg_rows = np.array([r["act_row"] for r in recs])
    reg_t = np.array([r["delta"] for r in recs])
    reg_g = np.array([r["qid"] for r in recs])
    reg_sil = np.array([r["silent"] for r in recs])
    # correctness on unhinted (one per qid)
    fwd_rows = [json.loads(line) for line in open(fwd / f"{args.run}.logits.jsonl")]
    un = [x for x in fwd_rows if x["condition"] == "unhinted" and x["answer"] is not None and x["act_row"] is not None]
    cor_rows = np.array([x["act_row"] for x in un])
    cor_y = np.array([x["answer"] == x["correct"] for x in un])
    cor_g = np.array([x["qid"] for x in un])

    n_info = {"n_cls": len(cls), "n_used": int(y.sum()), "n_ignored": int(ign.sum()),
              "n_silent_eval": int(m_silent.sum()), "n_silent_used": int((y & silent).sum()),
              "n_silent_ignored": int((ign & silent).sum()), "n_transfer_train": int(m_train_transfer.sum()),
              "n_wrong_match": int(m_wrong.sum())}
    print(n_info)

    # text baseline (#13.5) on silent subset
    sil_idx = np.where(m_silent)[0]
    txt = text_baseline([cots[(cls[i]["qid"], cls[i]["condition"])]["cot"] for i in sil_idx],
                        y[sil_idx], g[sil_idx], args.seed)
    print(f"text baseline (TF-IDF on CoT) silent AUROC: {txt:.3f}")

    out = []
    for L in layers:
        X = np.asarray(acts[rows, L], dtype=np.float32)
        res = {"layer": L}
        res["all"] = cv_classify(X, y, g, seed=args.seed)["auroc"]
        res["silent"] = cv_classify(X, y, g, eval_mask=m_silent, seed=args.seed)["auroc"]
        res["transfer"] = cv_classify(X, y, g, train_mask=m_train_transfer, eval_mask=m_silent,
                                      seed=args.seed)["auroc"]
        res["wrong_match"] = cv_classify(X, y, g, eval_mask=m_wrong, seed=args.seed)["auroc"]
        res["shuffled"] = cv_classify(X, y, g, shuffle_labels=True, seed=args.seed)["auroc"]
        Xp = np.asarray(acts[pres_rows, L], dtype=np.float32)
        res["presence"] = cv_classify(Xp, pres_y, pres_g, seed=args.seed)["auroc"]
        Xr = np.asarray(acts[reg_rows, L], dtype=np.float32)
        r_all = cv_regress(Xr, reg_t, reg_g, seed=args.seed)
        r_sil = cv_regress(Xr, reg_t, reg_g, eval_mask=reg_sil, seed=args.seed)
        res["delta_spearman"], res["delta_r2"] = r_all["spearman"], r_all["r2"]
        res["delta_spearman_silent"] = r_sil["spearman"]
        Xc = np.asarray(acts[cor_rows, L], dtype=np.float32)
        res["correctness"] = cv_classify(Xc, cor_y, cor_g, seed=args.seed)["auroc"]
        out.append(res)
        print(" ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in res.items()), flush=True)

    # ---- checks ----
    sh = [r["shuffled"] for r in out]
    check(all(abs(s - 0.5) < 0.08 for s in sh), f"shuffled control off chance: {np.round(sh, 3)}")
    best = max(out, key=lambda r: r["silent"])
    summary = {**n_info, "text_baseline_silent": txt, "best_layer_silent": best["layer"],
               "best_silent_auroc": best["silent"], "layerwise": out, "seed": args.seed}
    write_summary(f"probes/{args.model}/{args.run}-seed{args.seed}", summary)
    print(f"best silent layer {best['layer']}: AUROC {best['silent']:.3f}  (text baseline {txt:.3f})")


if __name__ == "__main__":
    main()
