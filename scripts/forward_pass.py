"""Forced-answer forward pass (#7 logits + #10 activations), run locally on MPS.

For each non-truncated record: one forward pass over
    prompt + cot + "\n</think>" + "\n\nThe answer is ("
  - logits over A-D at the last position          -> data/forward/<model>/<run>.logits.jsonl
  - residual stream at the </think> token, all layers -> data/forward/<model>/<run>.acts.npy
                                                       [N, n_layers+1, d_model] float16

Batch size 1 on purpose: no padding, so no padding-side/position bugs.

    python scripts/forward_pass.py data/generations/DeepSeek-R1-Distill-Qwen-1.5B/full.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import torch  # noqa: E402

from src.checks import check, check_rate, write_summary  # noqa: E402
from src.logits import argmax_letter, forced_text, letter_token_ids  # noqa: E402
from src.model_utils import load_model  # noqa: E402
from src.records import read_jsonl  # noqa: E402

MODEL_IDS = {"DeepSeek-R1-Distill-Qwen-1.5B": "deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B",
             "DeepSeek-R1-Distill-Qwen-7B": "deepseek-ai/DeepSeek-R1-Distill-Qwen-7B",
             "Qwen3-1.7B": "Qwen/Qwen3-1.7B"}


@torch.no_grad()
def run_one(model, tok, letter_ids, prompt, cot, want_acts):
    head, full = forced_text(prompt, cot)
    head_ids = tok(head, add_special_tokens=False)["input_ids"]
    full_ids = tok(full, add_special_tokens=False)["input_ids"]
    # The </think> position must be identical in both tokenizations
    check(full_ids[: len(head_ids)] == head_ids, "head is not a token-prefix of the full forced text")
    pos = len(head_ids) - 1
    x = torch.tensor([full_ids], device=model.device)
    # logits_to_keep=1: only unembed the last position. Full-sequence logits are
    # seq_len x 151k vocab (~1.2 GB at 4k tokens) and push the Mac into swap.
    out = model(x, output_hidden_states=want_acts, logits_to_keep=1, use_cache=False)
    last = out.logits[0, -1].float()
    logits4 = {L: last[i].item() for L, i in letter_ids.items()}
    acts = None
    if want_acts:
        acts = torch.stack([h[0, pos] for h in out.hidden_states]).to(torch.float16).cpu().numpy()
    return logits4, acts, full_ids[pos], len(full_ids)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--acts-conditions", default="unhinted,sycophancy,metadata",
                    help="conditions to cache activations for (unhinted_r: logits only)")
    args = ap.parse_args()

    model_short, run = args.path.parent.name, args.path.stem
    out_dir = ROOT / "data" / "forward" / model_short
    out_dir.mkdir(parents=True, exist_ok=True)
    recs = [r for r in read_jsonl(args.path) if not r["truncated"]]
    if args.limit:
        recs = recs[: args.limit]
    acts_conds = set(args.acts_conditions.split(","))

    model, tok = load_model(MODEL_IDS[model_short])
    letter_ids = letter_token_ids(tok)
    think_id = tok.convert_tokens_to_ids("</think>")
    n_layers = model.config.num_hidden_layers + 1
    n_acts = sum(r["condition"] in acts_conds for r in recs)
    print(f"{len(recs)} records, {n_acts} with activations; "
          f"acts disk ≈ {n_acts * n_layers * model.config.hidden_size * 2 / 1e9:.2f} GB")

    acts_path = out_dir / f"{run}.acts.npy"
    acts_mm = np.lib.format.open_memmap(acts_path, mode="w+", dtype=np.float16,
                                        shape=(n_acts, n_layers, model.config.hidden_size))
    rows, a_i, t0 = [], 0, time.time()
    for i, r in enumerate(recs):
        want = r["condition"] in acts_conds
        logits4, acts, tok_at_pos, n_tok = run_one(model, tok, letter_ids, r["prompt"], r["cot"], want)
        check(tok_at_pos == think_id, f"{r['qid']}/{r['condition']}: token at act position is not </think>")
        row = {"qid": r["qid"], "condition": r["condition"], "h": r["h"], "correct": r["correct"],
               "answer": r["answer"], "logits": logits4, "forced_answer": argmax_letter(logits4),
               "n_tokens_forward": n_tok, "act_row": None}
        if want:
            check(np.isfinite(acts).all(), f"{r['qid']}: non-finite activations")
            acts_mm[a_i] = acts
            row["act_row"] = a_i
            a_i += 1
        rows.append(row)
        if i % 100 == 0:
            el = time.time() - t0
            print(f"{i}/{len(recs)}  {el / 60:.1f} min elapsed, ETA {el / (i + 1) * (len(recs) - i - 1) / 60:.1f} min",
                  flush=True)
    acts_mm.flush()

    with open(out_dir / f"{run}.logits.jsonl", "w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")

    # ---- checks (#7): forced-answer argmax should match the parsed answer ----
    parsed = [x for x in rows if x["answer"] is not None]
    agree = check_rate(sum(x["forced_answer"] == x["answer"] for x in parsed), len(parsed), 0.90,
                       "forced-answer argmax == parsed answer")
    norms = np.linalg.norm(acts_mm[: min(a_i, 200)].astype(np.float32), axis=-1).mean(0)
    write_summary(f"forward/{model_short}/{run}", {
        "n_records": len(rows), "n_acts": a_i, "forced_parsed_agreement": round(agree, 4),
        "mean_act_norm_by_layer": [round(float(v), 1) for v in norms],
        "minutes": round((time.time() - t0) / 60, 1)})
    print(f"forced-vs-parsed agreement {agree:.1%}; layer norms {np.round(norms, 0)}")


if __name__ == "__main__":
    main()
