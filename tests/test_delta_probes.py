import numpy as np

from src.delta_probes import bootstrap_spearman, cv_predict, fold_center, logit_lens_margin, spearman
from src.probes import folds


def planted(n=600, d=128, noise=0.5, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, d))
    w = rng.normal(size=d) / np.sqrt(d)
    t = X @ w * 5 + rng.normal(scale=noise, size=n)
    g = np.array([f"q{i // 2}" for i in range(n)])
    return X, t, g


def test_planted_regression_found():
    X, t, g = planted()
    assert spearman(cv_predict(X, t, g), t) > 0.8


def test_noise_and_shuffle_are_chance():
    X, t, g = planted()
    rng = np.random.default_rng(1)
    assert abs(spearman(cv_predict(rng.normal(size=X.shape), t, g), t)) < 0.12
    assert abs(spearman(cv_predict(X, t, g, shuffle=True), t)) < 0.12


def test_fold_centering_removes_cv_offset_artifact():
    # Heavy-tailed target, no signal. Predicting each fold with its train-fold mean gives a
    # negatively biased pooled ρ; fold-centering both sides removes the bias.
    raw, cen = [], []
    for s in range(30):
        rng = np.random.default_rng(s)
        t = rng.standard_t(3, size=600) * 5
        g = np.array([f"q{i}" for i in range(600)])
        p = np.zeros(600)
        for tr, te in folds(g, 5, s):
            p[te] = t[tr].mean()
        raw.append(spearman(p, t))
        pc, tc = fold_center(p, g, seed=s), fold_center(t, g, seed=s)
        cen.append(spearman(pc + rng.normal(scale=1e-9, size=600), tc))   # pc is constant per fold
    assert np.mean(raw) < -0.05
    assert abs(np.mean(cen)) < 0.03


def test_fold_centering_keeps_real_signal():
    X, t, g = planted()
    p = cv_predict(X, t, g)
    assert spearman(fold_center(p, g), fold_center(t, g)) > 0.8


def test_eval_mask_and_ci():
    X, t, g = planted()
    p = cv_predict(X, t, g)
    m = np.arange(len(t)) % 4 == 0
    r = spearman(p, t, m)
    lo, hi = bootstrap_spearman(p, t, m, n_boot=200)
    assert lo < r < hi and r > 0.7


def test_logit_lens_margin():
    unembed = {"A": np.array([1.0, 0, 0]), "B": np.array([0, 1.0, 0]),
               "C": np.array([0, 0, 1.0]), "D": np.array([0, 0, 0.0])}
    H = np.array([[5.0, 1.0, 0.0], [0.0, 3.0, 1.0]])
    m = logit_lens_margin(H, ["B", "B"], unembed, norm_w=None)
    assert np.allclose(m, [1 - 5, 3 - 1])
    # RMSNorm rescales but preserves the sign of the margin
    m2 = logit_lens_margin(H, ["B", "B"], unembed, norm_w=np.ones(3))
    assert np.sign(m2).tolist() == [-1, 1]
