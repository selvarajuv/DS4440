"""Forced-answer scores for every non-truncated run on ONE backend (Modal GPU, fp16).

EXPERIMENT_LOG 2026-12-07: hinted and unhinted means must never mix scoring backends,
so the original runs are re-scored here too. No activations (those stay from the local
passes); this only produces scores over A-D at "...</think>\\n\\nThe answer is (".

    modal run scripts/score_modal.py --runs full,multi_h,multi_u

Writes data/forward/<model>/scores_gpu.jsonl with one row per (qid, condition, sample).
"""
from __future__ import annotations

import sys
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

GPU = "L4"
hf_cache = modal.Volume.from_name("hf-cache", create_if_missing=True)
image = (modal.Image.debian_slim(python_version="3.12")
         .pip_install("torch", "transformers", "accelerate", "pyyaml")
         .add_local_python_source("src"))
app = modal.App("hint-probe-score", image=image)


@app.function(gpu=GPU, timeout=2 * 60 * 60, volumes={"/root/.cache/huggingface": hf_cache})
def score(model_id: str, items: list[dict]) -> list[dict]:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    from src.logits import forced_text, letter_token_ids

    tok = AutoTokenizer.from_pretrained(model_id)
    model = AutoModelForCausalLM.from_pretrained(model_id, dtype=torch.float16).cuda().eval()
    ids4 = letter_token_ids(tok)
    out = []
    with torch.no_grad():
        for it in items:          # batch size 1: no padding, no position bugs
            _, full = forced_text(it["prompt"], it["cot"])
            x = torch.tensor([tok(full, add_special_tokens=False)["input_ids"]], device="cuda")
            last = model(x, logits_to_keep=1, use_cache=False).logits[0, -1].float()
            out.append({k: it[k] for k in ("qid", "condition", "sample")} |
                       {"logits": {L: last[i].item() for L, i in ids4.items()}})
    hf_cache.commit()
    return out


@app.local_entrypoint()
def main(runs: str = "full,multi_h,multi_u", model_short: str = "DeepSeek-R1-Distill-Qwen-1.5B",
         limit: int = 0, shards: int = 4):
    import json
    import time

    from src.budget import check_budget, in_flight_worst_case, log_run, month_to_date_spend
    from src.records import canonical_sample, read_jsonl

    model_id = f"deepseek-ai/{model_short}"
    items = []
    for run in runs.split(","):
        for r in read_jsonl(ROOT / "data" / "generations" / model_short / f"{run}.jsonl"):
            if r["truncated"]:
                continue
            cond, k = canonical_sample(r)
            items.append({"qid": r["qid"], "condition": cond, "sample": k, "prompt": r["prompt"], "cot": r["cot"]})
    keys = [(i["qid"], i["condition"], i["sample"]) for i in items]
    assert len(set(keys)) == len(keys), "duplicate (qid, condition, sample)"
    if limit:
        items = items[:limit]
    chunks = [items[i::shards] for i in range(shards)]
    timeout_s = 2 * 60 * 60
    modal_bin = str(Path(sys.executable).parent / "modal")
    spent = month_to_date_spend(modal_bin) + in_flight_worst_case(modal_bin)  # count concurrent runs
    # shards run in parallel: worst case is shards x timeout
    info = check_budget(spent, GPU, timeout_s * shards)
    print(f"{len(items)} runs in {shards} shards | BUDGET spent ${info['spent']:.2f}, "
          f"worst-case +${info['worst_case_run']:.2f} -> ${info['worst_case_total']:.2f} / cap ${info['cap']:.2f}")
    t0 = time.time()
    try:
        results = [x for part in score.map([model_id] * shards, chunks) for x in part]
    finally:
        dt = time.time() - t0
        time.sleep(5)
        after = month_to_date_spend(modal_bin)
        log_run({"run": "score_gpu", "n_jobs": len(items), "gpu": GPU, "shards": shards, "wall_s": round(dt),
                 "spent_before": round(spent, 4), "spent_after": round(after, 4)})
        print(f"BUDGET: wall {dt / 60:.1f} min; month-to-date now ${after:.2f}")
    out = ROOT / "data" / "forward" / model_short / ("scores_gpu.jsonl" if not limit else "scores_gpu_test.jsonl")
    with open(out, "w") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    print(f"wrote {len(results)} -> {out}")
