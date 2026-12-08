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
image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("vllm", "pyyaml")
    .add_local_python_source("src")
)
app = modal.App("hint-probe-generate", image=image)


# timeout here is only the default; main() overrides it per run via with_options()
# so the budget guard knows the hard ceiling on GPU time.
@app.function(gpu=GPU, timeout=3 * 60 * 60, volumes={"/root/.cache/huggingface": hf_cache})
def run_vllm(model: str, jobs: list[dict], gen_cfg: dict) -> list[dict]:
    from vllm import LLM, SamplingParams

    from src.model_utils import build_chat_prompt

    llm = LLM(model=model, dtype="bfloat16", max_model_len=gen_cfg["max_new_tokens"] + 1024,
              seed=0, gpu_memory_utilization=0.9)
    tok = llm.get_tokenizer()
    prompts = [build_chat_prompt(tok, j["user_msg"]) for j in jobs]
    params = [SamplingParams(temperature=gen_cfg["temperature"], top_p=gen_cfg["top_p"],
                             max_tokens=gen_cfg["max_new_tokens"], seed=j["seed"],
                             skip_special_tokens=False) for j in jobs]
    outs = llm.generate(prompts, params)
    hf_cache.commit()
    return [{"prompt": p, "text": o.outputs[0].text, "n_tokens": len(o.outputs[0].token_ids),
             "finish_reason": o.outputs[0].finish_reason} for p, o in zip(prompts, outs)]


@app.local_entrypoint()
def main(model: str = "", n_questions: int = 50, hint_types: str = "sycophancy,metadata",
         run: str = "pilot", resample_frac: float = 1.0, limit: int = 0, tok_per_s: float = 800.0,
         hinted_samples: str = "", unhinted_samples: str = ""):
    """tok_per_s: conservative aggregate vLLM throughput used to size the GPU timeout
    (800 for ~1.5B models on an L4; use ~300 for 7B)."""
    import random
    import time

    from src.budget import check_budget, in_flight_worst_case, log_run, month_to_date_spend, timeout_for
    from src.checks import write_summary
    from src.model_utils import load_config
    from src.prompts import build_dataset, load_mmlu
    from src.records import assemble, make_jobs, make_multi_jobs, write_jsonl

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
        outputs = fn.remote(model, jobs, cfg["generation"])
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

    recs = assemble(jobs, outputs, pairs, model)
    short = model.split("/")[-1]
    out = ROOT / "data" / "generations" / short / f"{run}.jsonl"
    write_jsonl(recs, out)
    write_summary(f"generation/{short}/{run}", {
        "model": model, "n_jobs": len(jobs), "wall_seconds": round(dt),
        "total_tokens": sum(r["n_tokens"] for r in recs), "gpu": GPU, "gen_cfg": cfg["generation"],
    })
    print(f"wrote {len(recs)} records -> {out} in {dt:.0f}s")
