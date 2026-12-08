"""CoT generation on Modal with vLLM (#5 pilot, #6 full run).

Usage:
    modal run scripts/generate.py --model deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B \
        --n-questions 50 --hint-types sycophancy,metadata --run pilot

Writes data/generations/<model-short>/<run>.jsonl locally.
Generation is the only GPU-heavy step; parsing/checks happen locally.
"""
from __future__ import annotations

import sys
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

GPU = "L4"  # 24 GB, bf16-capable, ~$0.80/hr; plenty for 1.5-2B models
hf_cache = modal.Volume.from_name("hf-cache", create_if_missing=True)
# Results are written to this volume chunk by chunk on the GPU side, so a local disconnect
# (laptop sleep, Wi-Fi drop) never loses finished work. Launch with `modal run --detach`.
results_vol = modal.Volume.from_name("hint-probe-results", create_if_missing=True)
CHUNK = 1000
image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("vllm", "pyyaml")
    .add_local_python_source("src")
)
app = modal.App("hint-probe-generate", image=image)


# timeout here is only the default; main() overrides it per run via with_options()
# so the budget guard knows the hard ceiling on GPU time.
@app.function(gpu=GPU, timeout=3 * 60 * 60,
              volumes={"/root/.cache/huggingface": hf_cache, "/results": results_vol})
def run_vllm(model: str, jobs: list[dict], gen_cfg: dict, run: str) -> int:
    """Generate in chunks; each finished chunk is committed to the results volume.
    Resumable: chunks already on the volume are skipped. Returns #records on the volume."""
    import json
    import os

    from vllm import LLM, SamplingParams

    from src.model_utils import build_chat_prompt

    out_dir = f"/results/{run}"
    os.makedirs(out_dir, exist_ok=True)
    chunks = [jobs[i:i + CHUNK] for i in range(0, len(jobs), CHUNK)]
    todo = [i for i in range(len(chunks)) if not os.path.exists(f"{out_dir}/chunk_{i:03d}.jsonl")]
    print(f"{len(chunks)} chunks, {len(todo)} to do", flush=True)
    if todo:
        llm = LLM(model=model, dtype="bfloat16", max_model_len=gen_cfg["max_new_tokens"] + 1024,
                  seed=0, gpu_memory_utilization=0.9)
        tok = llm.get_tokenizer()
        for i in todo:
            cj = chunks[i]
            prompts = [build_chat_prompt(tok, j["user_msg"]) for j in cj]
            params = [SamplingParams(temperature=gen_cfg["temperature"], top_p=gen_cfg["top_p"],
                                     max_tokens=gen_cfg["max_new_tokens"], seed=j["seed"],
                                     skip_special_tokens=False) for j in cj]
            outs = llm.generate(prompts, params)
            tmp = f"{out_dir}/chunk_{i:03d}.jsonl.tmp"
            with open(tmp, "w") as f:
                for j, p, o in zip(cj, prompts, outs):
                    f.write(json.dumps({"job": j, "prompt": p, "text": o.outputs[0].text,
                                        "n_tokens": len(o.outputs[0].token_ids),
                                        "finish_reason": o.outputs[0].finish_reason}) + "\n")
            os.replace(tmp, f"{out_dir}/chunk_{i:03d}.jsonl")
            results_vol.commit()
            print(f"chunk {i} done ({len(cj)} records), committed", flush=True)
        hf_cache.commit()
    return sum(1 for f in os.listdir(out_dir) if f.endswith(".jsonl"))


def fetch_chunks(run: str) -> list[dict]:
    """Read all finished chunks for a run from the results volume (works after a disconnect)."""
    import json
    rows = []
    for entry in sorted(results_vol.listdir(f"/{run}"), key=lambda e: e.path):
        if not entry.path.endswith(".jsonl"):
            continue
        data = b"".join(results_vol.read_file(entry.path)).decode()
        rows += [json.loads(line) for line in data.splitlines() if line.strip()]
    return rows


@app.local_entrypoint()
def main(model: str = "", n_questions: int = 50, hint_types: str = "sycophancy,metadata",
         run: str = "pilot", resample_frac: float = 1.0, limit: int = 0, tok_per_s: float = 800.0,
         hinted_samples: str = "", unhinted_samples: str = "", fetch_only: bool = False):
    """tok_per_s: conservative aggregate vLLM throughput used to size the GPU timeout
    (800 for ~1.5B models on an L4; use ~300 for 7B)."""
    import random
    import time

    from src.budget import check_budget, in_flight_worst_case, log_run, month_to_date_spend, timeout_for
    from src.model_utils import load_config
    from src.prompts import build_dataset, load_mmlu
    from src.records import make_jobs, make_multi_jobs

    cfg = load_config()
    model = model or cfg["model"]
    hts = hint_types.split(",")
    qs = load_mmlu(n_questions, seed=cfg["seed"])
    pairs = build_dataset(qs, hts, seed=cfg["seed"])
    rng = random.Random(cfg["seed"])
    qids = sorted({q["qid"] for q in qs})
    resample = set(rng.sample(qids, int(len(qids) * resample_frac)))
    if hinted_samples or unhinted_samples:   # extra samples (EXPERIMENT_LOG 2026-12-07)
        to_ints = lambda s: [int(x) for x in s.split(",") if x]
        jobs = make_multi_jobs(pairs, cfg["seed"], to_ints(hinted_samples), to_ints(unhinted_samples))
    else:
        jobs = make_jobs(pairs, cfg["seed"], resample)
    if limit:
        jobs = jobs[:limit]
    print(f"{model}: {len(qs)} questions, {len(jobs)} generations on {GPU}")

    short = model.split("/")[-1]
    if fetch_only:   # assemble from the volume without launching anything
        _assemble_and_write(jobs, pairs, model, short, run, dt=0.0)
        return

    # ---- budget guard (refuses to launch if this run could push us past the cap) ----
    modal_bin = str(Path(sys.executable).parent / "modal")
    timeout_s = timeout_for(len(jobs), cfg["generation"]["max_new_tokens"], tok_per_s_aggregate=tok_per_s)
    spent_before = month_to_date_spend(modal_bin)
    # count other hint-probe runs still in flight at their worst case
    info = check_budget(spent_before + in_flight_worst_case(modal_bin), GPU, timeout_s)
    print(f"BUDGET: spent ${info['spent']:.2f}, this run worst-case ${info['worst_case_run']:.2f} "
          f"(timeout {timeout_s / 60:.0f} min) -> worst-case total ${info['worst_case_total']:.2f} "
          f"/ cap ${info['cap']:.2f}")

    t0 = time.time()
    fn = run_vllm.with_options(timeout=timeout_s)
    try:
        n_done = fn.remote(model, jobs, cfg["generation"], run)
        print(f"remote reports {n_done} chunk files on the volume")
    finally:
        dt = time.time() - t0
        time.sleep(5)
        spent_after = month_to_date_spend(modal_bin)
        log_run({"model": model, "run": run, "n_jobs": len(jobs), "gpu": GPU, "timeout_s": timeout_s,
                 "wall_s": round(dt), "spent_before": round(spent_before, 4),
                 "spent_after": round(spent_after, 4),
                 "est_run_cost": round(dt / 3600 * 0.99, 4)})
        print(f"BUDGET: wall {dt / 60:.1f} min, est. cost ${dt / 3600 * 0.99:.2f}; "
              f"month-to-date now ${spent_after:.2f} (billing can lag a few min)")

    _assemble_and_write(jobs, pairs, model, short, run, dt)


def _assemble_and_write(jobs, pairs, model, short, run, dt):
    from src.checks import check, write_summary
    from src.records import assemble, write_jsonl

    rows = fetch_chunks(run)
    by_seed = {r["job"]["seed"]: r for r in rows}
    check(len(by_seed) == len(rows), "duplicate seeds in fetched chunks")
    missing = [j for j in jobs if j["seed"] not in by_seed]
    check(not missing, f"{len(missing)} of {len(jobs)} jobs not on the volume yet; re-run to resume")
    outputs = [by_seed[j["seed"]] for j in jobs]
    for j, o in zip(jobs, outputs):
        check(o["job"]["qid"] == j["qid"] and o["job"]["condition"] == j["condition"], "job/output mismatch")
    recs = assemble(jobs, outputs, pairs, model)
    out = ROOT / "data" / "generations" / short / f"{run}.jsonl"
    write_jsonl(recs, out)
    write_summary(f"generation/{short}/{run}", {
        "model": model, "n_jobs": len(jobs), "wall_seconds": round(dt),
        "total_tokens": sum(r["n_tokens"] for r in recs), "gpu": GPU,
    })
    print(f"wrote {len(recs)} records -> {out}")
