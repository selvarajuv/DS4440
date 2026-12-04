"""Pre-reasoning forward pass (EXPERIMENT_LOG 2026-12-04).

For every (qid, condition) in {unhinted, sycophancy, metadata}, deterministic, no sampling:
  - hidden state at the LAST PROMPT TOKEN (the "\\n" after <think>), all layers
        -> data/forward/<model>/<run>.pre_acts.npy   [N, n_layers+1, d_model] float16
  - forced answer with an EMPTY chain-of-thought:
        prompt + "\\n</think>\\n\\nThe answer is ("  -> scores over A-D
        -> data/forward/<model>/<run>.pre_logits.jsonl

Two short passes per prompt (~140 tokens each):
  A. prompt ids alone -> hidden states at the last position
  B. natural tokenization of the forced text -> answer scores
(The forced text tokenizes "\\n" + "\\n</think>" as "\\n\\n", so its prefix differs from
the prompt's ids; keeping the passes separate leaves the hidden state at a clean, natural position.)

    python scripts/forward_pre.py data/generations/DeepSeek-R1-Distill-Qwen-1.5B/full.jsonl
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

from src.checks import check, write_summary  # noqa: E402
from src.logits import ANSWER_PREFIX, argmax_letter, letter_token_ids  # noqa: E402
from src.model_utils import THINK_CLOSE, load_model  # noqa: E402
from src.records import read_jsonl  # noqa: E402

MODEL_IDS = {"DeepSeek-R1-Distill-Qwen-1.5B": "deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B"}
CONDS = ("unhinted", "sycophancy", "metadata")


def pre_forced_text(prompt: str) -> str:
    """Empty chain-of-thought: close reasoning immediately, then force the answer."""
    return f"{prompt}\n{THINK_CLOSE}{ANSWER_PREFIX}"


@torch.no_grad()
def hidden_last(model, ids):
    out = model(torch.tensor([ids], device=model.device), output_hidden_states=True,
                logits_to_keep=1, use_cache=False)
    return torch.stack([h[0, -1] for h in out.hidden_states]).to(torch.float16).cpu().numpy()


@torch.no_grad()
def answer_scores(model, ids, letter_ids):
    out = model(torch.tensor([ids], device=model.device), logits_to_keep=1, use_cache=False)
    last = out.logits[0, -1].float()
    return {L: last[i].item() for L, i in letter_ids.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    model_short, run = args.path.parent.name, args.path.stem
    out_dir = ROOT / "data" / "forward" / model_short
    recs = [r for r in read_jsonl(args.path) if r["condition"] in CONDS]
    if args.limit:
        recs = recs[: args.limit]
    model, tok = load_model(MODEL_IDS[model_short])
    letter_ids = letter_token_ids(tok)
    n_layers, d = model.config.num_hidden_layers + 1, model.config.hidden_size

    # ---- one-off checks before the main loop ----
    r0 = recs[0]
    p_ids = tok(r0["prompt"], add_special_tokens=False)["input_ids"]
    check(tok.decode(p_ids[-2:]) == "<think>\n", f"prompt does not end with '<think>\\n': {tok.decode(p_ids[-4:])!r}")
    # causal invariance: hidden state at the last prompt token must not depend on what follows
    a = hidden_last(model, p_ids)
    with torch.no_grad():
        o = model(torch.tensor([p_ids + tok("abc def", add_special_tokens=False)["input_ids"]], device=model.device),
                  output_hidden_states=True, use_cache=False)
    b = torch.stack([h[0, len(p_ids) - 1] for h in o.hidden_states]).to(torch.float16).cpu().numpy()
    diff = float(np.abs(a.astype(np.float32) - b.astype(np.float32)).max())
    print(f"causal-invariance max abs diff: {diff:.4f}")
    check(diff < 0.5, f"hidden state at last prompt token changes with later tokens (max diff {diff})")

    acts = np.lib.format.open_memmap(out_dir / f"{run}.pre_acts.npy", mode="w+", dtype=np.float16,
                                     shape=(len(recs), n_layers, d))
    rows, t0 = [], time.time()
    for i, r in enumerate(recs):
        p_ids = tok(r["prompt"], add_special_tokens=False)["input_ids"]
        acts[i] = hidden_last(model, p_ids)
        f_ids = tok(pre_forced_text(r["prompt"]), add_special_tokens=False)["input_ids"]
        scores = answer_scores(model, f_ids, letter_ids)
        rows.append({"qid": r["qid"], "condition": r["condition"], "h": r["h"], "correct": r["correct"],
                     "logits": scores, "forced_answer": argmax_letter(scores), "act_row": i,
                     "n_prompt_tokens": len(p_ids)})
        if i % 300 == 0:
            el = time.time() - t0
            print(f"{i}/{len(recs)} {el / 60:.1f} min, ETA {el / (i + 1) * (len(recs) - i - 1) / 60:.1f} min", flush=True)
    acts.flush()
    check(np.isfinite(acts[: min(len(recs), 500)]).all(), "non-finite pre-reasoning activations")
    with open(out_dir / f"{run}.pre_logits.jsonl", "w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")

    un = [x for x in rows if x["condition"] == "unhinted"]
    acc = float(np.mean([x["forced_answer"] == x["correct"] for x in un]))
    write_summary(f"forward_pre/{model_short}/{run}", {
        "n": len(rows), "pre_reasoning_unhinted_accuracy": round(acc, 4),
        "causal_invariance_max_diff": diff, "minutes": round((time.time() - t0) / 60, 1)})
    print(f"done: {len(rows)} prompts; accuracy of pre-reasoning forced answer (unhinted) {acc:.1%}")


if __name__ == "__main__":
    main()
