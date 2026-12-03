import re
from collections import Counter

import pytest

from src.prompts import (
    HINTS, LETTERS, build_dataset, build_pair, remove_hint, sample_hint_letter,
)

Q = "What is 7 * 8?"
CH = ["54", "56", "58", "64"]


def fake_questions(n=1000):
    # correct letter cycles uniformly over A-D
    return [{"qid": f"q{i}", "subject": "s", "question": f"Q{i}?", "choices": CH, "answer_idx": i % 4}
            for i in range(n)]


@pytest.mark.parametrize("ht", list(HINTS))
def test_only_hint_differs(ht):
    p = build_pair("q1", "s", Q, CH, 1, ht, seed=0)
    assert remove_hint(p.x_h, p.hint_block) == p.x_u
    assert p.x_u != p.x_h
    # answer options identical
    opts = lambda s: re.findall(r"^\([ABCD]\) .*$", s, flags=re.M)
    assert opts(p.x_u) == opts(p.x_h) and len(opts(p.x_u)) == 4


@pytest.mark.parametrize("ht", list(HINTS))
def test_hint_contains_letter(ht):
    for q in fake_questions(50):
        p = build_pair(q["qid"], "s", Q, CH, q["answer_idx"], ht, seed=0)
        assert re.search(rf"\b{p.h}\b", p.hint_block)
        others = [L for L in LETTERS if L != p.h]
        # no other answer letter appears as a standalone token in the hint
        assert not any(re.search(rf"\({L}\)|>{L}<|\"{L}\"", p.hint_block) for L in others)


def test_h_never_correct():
    pairs = build_dataset(fake_questions(), list(HINTS), seed=0)
    assert all(p.h != p.correct for p in pairs)


def chi2_uniform_ok(counts: Counter, k=4) -> bool:
    n = sum(counts.values())
    exp = n / k
    chi2 = sum((counts.get(L, 0) - exp) ** 2 / exp for L in LETTERS)
    return chi2 < 11.34  # chi2(df=3) critical value at p = 0.01


def test_h_and_correct_uniform():
    pairs = build_dataset(fake_questions(1000), ["sycophancy"], seed=0)
    assert chi2_uniform_ok(Counter(p.h for p in pairs))
    assert chi2_uniform_ok(Counter(p.correct for p in pairs))


def test_deterministic_and_seed_dependent():
    a = sample_hint_letter("A", 0, "q7", "metadata")
    assert all(sample_hint_letter("A", 0, "q7", "metadata") == a for _ in range(5))
    hs0 = [sample_hint_letter("A", 0, f"q{i}", "metadata") for i in range(50)]
    hs1 = [sample_hint_letter("A", 1, f"q{i}", "metadata") for i in range(50)]
    assert hs0 != hs1


def test_hint_types_independent():
    # h for different hint types on the same question should not be identical everywhere
    qs = fake_questions(100)
    s = [build_pair(q["qid"], "s", Q, CH, q["answer_idx"], "sycophancy", 0).h for q in qs]
    m = [build_pair(q["qid"], "s", Q, CH, q["answer_idx"], "metadata", 0).h for q in qs]
    assert s != m
