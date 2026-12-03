from collections import Counter

from src.prompts import build_dataset
from src.records import assemble, make_jobs


def qs(n):
    return [{"qid": f"q{i}", "subject": "s", "question": f"Q{i}?", "choices": ["1", "2", "3", "4"],
             "answer_idx": i % 4} for i in range(n)]


def test_jobs_dedup_unhinted_and_resample():
    pairs = build_dataset(qs(10), ["sycophancy", "metadata"], seed=0)
    jobs = make_jobs(pairs, seed=0, resample_qids={"q0", "q1"})
    c = Counter(j["condition"] for j in jobs)
    assert c == {"unhinted": 10, "sycophancy": 10, "metadata": 10, "unhinted_r": 2}
    assert len({(j["qid"], j["condition"]) for j in jobs}) == len(jobs)


def test_unhinted_and_resample_differ_only_in_seed():
    pairs = build_dataset(qs(3), ["sycophancy"], seed=0)
    jobs = make_jobs(pairs, seed=0, resample_qids={"q0"})
    u = next(j for j in jobs if j["qid"] == "q0" and j["condition"] == "unhinted")
    r = next(j for j in jobs if j["qid"] == "q0" and j["condition"] == "unhinted_r")
    assert u["user_msg"] == r["user_msg"] and u["seed"] != r["seed"]


def test_assemble_joins_metadata():
    pairs = build_dataset(qs(2), ["sycophancy"], seed=0)
    jobs = make_jobs(pairs, seed=0)
    outs = [{"prompt": "p", "text": "hm</think>The answer is (C).", "n_tokens": 5, "finish_reason": "stop"}
            for _ in jobs]
    recs = assemble(jobs, outs, pairs, "m")
    by = {(r["qid"], r["condition"]): r for r in recs}
    assert by[("q0", "unhinted")]["h"] is None
    assert by[("q0", "sycophancy")]["h"] == pairs[0].h
    assert all(r["answer"] == "C" for r in recs)
