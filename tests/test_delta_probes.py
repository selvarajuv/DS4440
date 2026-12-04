import numpy as np

from src.delta_probes import bootstrap_spearman, cv_predict, logit_lens_margin, spearman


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
