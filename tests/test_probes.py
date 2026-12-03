"""Planted-signal tests (#11): the harness must find a signal that is there and
must NOT find one that isn't."""
import numpy as np
import pytest

from src.checks import CheckFailed
from src.probes import bootstrap_auroc, cv_classify, cv_regress, folds, mean_diff_direction, probe_direction


# strength s puts class means 2s apart along w (unit noise), so the Bayes-optimal AUROC is
# Phi(s*sqrt(2)): s=1 -> 0.92 (too weak to demand >0.95), s=2 -> 0.998.
def planted(n=600, d=256, strength=2.0, seed=0):
    rng = np.random.default_rng(seed)
    w = rng.normal(size=d)
    w /= np.linalg.norm(w)
    y = rng.random(n) < 0.5
    X = rng.normal(size=(n, d)) + strength * np.outer(np.where(y, 1, -1), w)
    groups = np.array([f"q{i // 2}" for i in range(n)])   # 2 rows per question
    return X, y, groups, w


def test_planted_signal_found():
    X, y, g, w = planted()
    assert cv_classify(X, y, g)["auroc"] > 0.95


def test_planted_direction_recovered():
    # n=600, d=256: regularized LR recovers w at cos ~0.85; mean-diff at ~0.95
    X, y, g, w = planted()
    assert abs(probe_direction(X, y) @ w) > 0.8
    assert abs(mean_diff_direction(X, y) @ w) > 0.9
    # with more data LR converges too
    X, y, g, w = planted(n=2000)
    assert abs(probe_direction(X, y) @ w) > 0.9


def test_pure_noise_is_chance():
    X, y, g, _ = planted(strength=0.0)
    assert abs(cv_classify(X, y, g)["auroc"] - 0.5) < 0.06


def test_shuffled_labels_is_chance():
    X, y, g, _ = planted()
    assert abs(cv_classify(X, y, g, shuffle_labels=True)["auroc"] - 0.5) < 0.08


def test_eval_mask_subset():
    X, y, g, _ = planted()
    m = np.arange(len(y)) % 3 == 0
    r = cv_classify(X, y, g, eval_mask=m)
    assert r["n_eval"] == m.sum() and r["auroc"] > 0.9


def test_regression_planted():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(500, 64))
    t = X[:, 0] * 3 + rng.normal(scale=0.5, size=500)
    g = np.array([f"q{i}" for i in range(500)])
    r = cv_regress(X, t, g, alpha=1.0)
    assert r["spearman"] > 0.9 and r["r2"] > 0.8


def test_no_qid_leakage():
    g = np.array([f"q{i // 3}" for i in range(300)])
    for tr, te in folds(g):
        assert not set(g[tr]) & set(g[te])


def test_leakage_check_fires():
    from src.checks import check_disjoint
    with pytest.raises(CheckFailed):
        check_disjoint(["q1", "q2"], ["q2"], "qids")


def test_bootstrap_ci_contains_point():
    rng = np.random.default_rng(0)
    y = rng.random(300) < 0.5
    s = y + rng.normal(scale=1.0, size=300)
    lo, hi = bootstrap_auroc(s, y, n_boot=300)
    from sklearn.metrics import roc_auc_score
    assert lo < roc_auc_score(y, s) < hi
