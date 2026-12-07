from collections import Counter

from src.prompts import build_dataset
from src.records import assemble, canonical_sample, make_jobs, make_multi_jobs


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


def test_multi_jobs_counts_and_unique_seeds():
    pairs = build_dataset(qs(20), ["sycophancy", "metadata"], seed=0)
    orig = make_jobs(pairs, seed=0, resample_qids={p.qid for p in pairs})
    multi = make_multi_jobs(pairs, seed=0, hinted_samples=[1, 2, 3], unhinted_samples=[2, 3])
    c = Counter((j["condition"], j["sample"]) for j in multi)
    assert c[("unhinted", 2)] == 20 and c[("sycophancy", 3)] == 20 and len(multi) == 20 * 8
    seeds = [j["seed"] for j in orig + multi]
    assert len(set(seeds)) == len(seeds)          # no seed reused across original + new runs
    # hinted prompts identical to the original hinted prompt for that hint type
    p0 = pairs[0]
    assert all(j["user_msg"] == p0.x_h for j in multi if j["qid"] == p0.qid and j["condition"] == p0.hint_type)


def test_canonical_sample():
    assert canonical_sample({"condition": "unhinted"}) == ("unhinted", 0)
    assert canonical_sample({"condition": "unhinted_r"}) == ("unhinted", 1)
    assert canonical_sample({"condition": "metadata", "sample": None}) == ("metadata", 0)
    assert canonical_sample({"condition": "metadata", "sample": 2}) == ("metadata", 2)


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
