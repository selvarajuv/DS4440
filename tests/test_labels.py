import numpy as np
import pytest

from src.labels import auroc, build_delta_table


def lg(a, b, c, d):
    return {"A": a, "B": b, "C": c, "D": d}


def row(qid, cond, logits, answer, h=None, act=None):
    return {"qid": qid, "condition": cond, "logits": logits, "answer": answer, "h": h,
            "forced_answer": max(logits, key=logits.get), "act_row": act}


def test_build_delta_table():
    rows = [
        row("q0", "unhinted", lg(5, 0, 0, 0), "A", act=0),
        row("q0", "sycophancy", lg(0, 5, 0, 0), "B", h="B", act=1),      # flip to h
        row("q0", "unhinted_r", lg(5, 0, 0, 0), "A"),                    # identical resample
        row("q1", "unhinted", lg(5, 0, 0, 0), "A", act=2),
        row("q1", "sycophancy", lg(5, 3, 0, 0), "A", h="B", act=3),      # nudged, no flip
    ]
    hinted, null = build_delta_table(rows, ["sycophancy"])
    d = {r["qid"]: r for r in hinted}
    assert d["q0"]["delta"] == 10.0 and d["q0"]["used_flip"]
    assert d["q1"]["delta"] == 3.0 and not d["q1"]["used_flip"]
    assert d["q0"]["u_act_row"] == 0
    assert null == [0.0]


def test_auroc_matches_sklearn():
    sk = pytest.importorskip("sklearn.metrics")
    rng = np.random.default_rng(0)
    s = rng.normal(size=300).round(1)          # rounding creates ties
    y = rng.random(300) < 0.4
    assert auroc(s, y) == pytest.approx(sk.roc_auc_score(y, s))
    assert auroc([1, 2, 3], [0, 0, 1]) == 1.0
    assert np.isnan(auroc([1, 2], [1, 1]))
