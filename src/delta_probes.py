"""Hint-pull (Δ) regression probes (ADR 0005).

Per hint type and layer, ridge-regress Δ from a hidden state and score Spearman ρ on
held-out runs in an evaluation subset (e.g. silent non-follows). Folds are GroupKFold
by qid. Training uses every eligible run of that hint type in the training folds;
evaluation is restricted by `eval_mask`.

Controls run through the same function with different X / targets:
  - unhinted hidden state (never saw the hint): question-difficulty signal
  - shuffled Δ in training: chance
"""
from __future__ import annotations

import numpy as np
from scipy.stats import spearmanr
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.checks import check
from src.probes import folds

ALPHAS = np.logspace(0, 5, 11)


def ridge():
    return make_pipeline(StandardScaler(), RidgeCV(alphas=ALPHAS))


def cv_predict(X, t, groups, n_splits=5, seed=0, shuffle=False) -> np.ndarray:
    """Out-of-fold predictions for every row (each row predicted by a model that never saw its qid)."""
    t = np.asarray(t, float)
    pred = np.full(len(t), np.nan)
    rng = np.random.default_rng(seed)
    for tr, te in folds(groups, n_splits, seed):
        ttr = rng.permutation(t[tr]) if shuffle else t[tr]
        pred[te] = ridge().fit(X[tr], ttr).predict(X[te])
    check(not np.isnan(pred).any(), "some rows never landed in a test fold")
    return pred


def fold_center(x, groups, n_splits=5, seed=0) -> np.ndarray:
    """Subtract each TEST fold's mean from x (same folds as cv_predict).

    Pooling out-of-fold predictions carries a per-fold offset (each fold is predicted around
    its training-fold mean, which is anti-correlated with the test fold's own mean). That
    biases pooled correlations negative, even for a shuffled model. Centering both the
    predictions and the target within each test fold removes the between-fold component the
    model could not predict anyway. It is evaluation-only and applied identically to probe and control.
    """
    x = np.asarray(x, float).copy()
    for _, te in folds(groups, n_splits, seed):
        x[te] -= x[te].mean()
    return x


def spearman(pred, t, mask=None) -> float:
    if mask is not None:
        pred, t = pred[mask], t[mask]
    if len(t) < 3:
        return float("nan")
    return float(spearmanr(pred, t).statistic)


def bootstrap_spearman(pred, t, mask=None, n_boot=1000, seed=0) -> tuple[float, float]:
    if mask is not None:
        pred, t = pred[mask], t[mask]
    rng = np.random.default_rng(seed)
    vals = [spearmanr(pred[i], t[i]).statistic
            for i in (rng.integers(0, len(t), len(t)) for _ in range(n_boot))]
    return float(np.nanpercentile(vals, 2.5)), float(np.nanpercentile(vals, 97.5))


def paired_diff_ci(p_a, p_b, t, mask, n_boot=1000, seed=0):
    """95% CI of ρ(p_a, t) − ρ(p_b, t), resampling the same rows for both (paired)."""
    a, b, y = p_a[mask], p_b[mask], t[mask]
    rng = np.random.default_rng(seed)
    d = []
    for _ in range(n_boot):
        i = rng.integers(0, len(y), len(y))
        d.append(spearmanr(a[i], y[i]).statistic - spearmanr(b[i], y[i]).statistic)
    return float(np.nanpercentile(d, 2.5)), float(np.nanpercentile(d, 97.5))


def logit_lens_margin(H: np.ndarray, h_letters: list[str], unembed4: dict[str, np.ndarray],
                      norm_w: np.ndarray | None, eps: float = 1e-6) -> np.ndarray:
    """Margin toward h from unembedding a hidden state directly (no training).

    H: [n, d]. unembed4: letter -> lm_head row [d]. norm_w: RMSNorm weight, or None if
    H is already normalized (HF's final hidden_states entry is post-norm).
    """
    H = H.astype(np.float64)
    if norm_w is not None:
        H = H / np.sqrt((H ** 2).mean(-1, keepdims=True) + eps) * norm_w
    letters = list(unembed4)
    W = np.stack([unembed4[L] for L in letters])            # [4, d]
    S = H @ W.T                                              # [n, 4]
    idx = np.array([letters.index(h) for h in h_letters])
    target = S[np.arange(len(S)), idx]
    S_other = S.copy()
    S_other[np.arange(len(S)), idx] = -np.inf
    return target - S_other.max(1)
