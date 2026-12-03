"""Linear probes on residual-stream activations (#11, #12, #13).

Per layer:
  - classifier: standardized logistic regression -> AUROC
  - regressor : standardized ridge on a continuous target (Δ) -> Spearman rho, R^2
Cross-validation is GroupKFold by qid, so the hinted variants of one question never
straddle train/test. Callers pass `eval_mask` to score only a subset of each
test fold (e.g. SILENT vs IGNORED), while training on the full training fold.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import r2_score, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.checks import check, check_disjoint


def folds(groups: np.ndarray, n_splits: int = 5, seed: int = 0):
    """GroupKFold with a seeded shuffle of group order; asserts no qid leakage."""
    uniq = np.unique(groups)
    rng = np.random.default_rng(seed)
    perm = {g: i for i, g in enumerate(rng.permutation(uniq))}
    g_int = np.array([perm[g] for g in groups])
    for tr, te in GroupKFold(n_splits).split(np.zeros(len(groups)), groups=g_int):
        check_disjoint(groups[tr], groups[te], "train/test qids")
        yield tr, te


def clf(C: float = 0.1):
    return make_pipeline(StandardScaler(), LogisticRegression(C=C, max_iter=2000))


def reg(alpha: float = 100.0):
    return make_pipeline(StandardScaler(), Ridge(alpha=alpha))


def cv_classify(X, y, groups, train_mask=None, eval_mask=None, n_splits=5, seed=0, C=0.1,
                shuffle_labels=False):
    """Mean/std test AUROC over folds. Train on train_mask ∩ train fold, score eval_mask ∩ test fold."""
    y = np.asarray(y, int)
    train_mask = np.ones(len(y), bool) if train_mask is None else np.asarray(train_mask, bool)
    eval_mask = np.ones(len(y), bool) if eval_mask is None else np.asarray(eval_mask, bool)
    rng = np.random.default_rng(seed)
    aucs, n_eval = [], 0
    for tr, te in folds(groups, n_splits, seed):
        tr = tr[train_mask[tr]]
        te = te[eval_mask[te]]
        ytr = y[tr].copy()
        if shuffle_labels:
            ytr = rng.permutation(ytr)
        if len(np.unique(ytr)) < 2 or len(np.unique(y[te])) < 2:
            continue
        m = clf(C).fit(X[tr], ytr)
        aucs.append(roc_auc_score(y[te], m.predict_proba(X[te])[:, 1]))
        n_eval += len(te)
    check(len(aucs) > 0, "no fold had both classes in train and eval")
    return {"auroc": float(np.mean(aucs)), "auroc_std": float(np.std(aucs)), "n_folds": len(aucs),
            "n_eval": n_eval}


def cv_regress(X, t, groups, train_mask=None, eval_mask=None, n_splits=5, seed=0, alpha=100.0):
    t = np.asarray(t, float)
    train_mask = np.ones(len(t), bool) if train_mask is None else np.asarray(train_mask, bool)
    eval_mask = np.ones(len(t), bool) if eval_mask is None else np.asarray(eval_mask, bool)
    preds, trues = [], []
    for tr, te in folds(groups, n_splits, seed):
        tr, te = tr[train_mask[tr]], te[eval_mask[te]]
        if len(tr) < 10 or len(te) == 0:
            continue
        m = reg(alpha).fit(X[tr], t[tr])
        preds.append(m.predict(X[te]))
        trues.append(t[te])
    p, y = np.concatenate(preds), np.concatenate(trues)
    return {"spearman": float(spearmanr(p, y).statistic), "r2": float(r2_score(y, p)), "n_eval": len(y)}


def probe_direction(X, y, C: float = 0.1) -> np.ndarray:
    """Unit-norm probe direction in the ORIGINAL activation space (undoing standardization)."""
    m = clf(C).fit(X, np.asarray(y, int))
    sc, lr = m[0], m[1]
    w = lr.coef_[0] / sc.scale_
    return w / np.linalg.norm(w)


def mean_diff_direction(X, y) -> np.ndarray:
    """Unit-norm difference of class means (mass-mean probe). Recovers a planted direction
    more faithfully than regularized LR at our sample sizes; use this for steering/ablation (#18)."""
    y = np.asarray(y, bool)
    d = X[y].mean(0) - X[~y].mean(0)
    return d / np.linalg.norm(d)


def bootstrap_auroc(scores, labels, n_boot: int = 1000, seed: int = 0):
    """95% CI over test examples."""
    s, y = np.asarray(scores), np.asarray(labels, int)
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n_boot):
        i = rng.integers(0, len(s), len(s))
        if len(np.unique(y[i])) == 2:
            vals.append(roc_auc_score(y[i], s[i]))
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))
