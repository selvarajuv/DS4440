"""Smoke test (#2): load model, template a trivial MCQ, generate one CoT, verify reasoning.

Usage:
    python scripts/smoke.py                       # model from configs/default.yaml
    python scripts/smoke.py --model Qwen/Qwen3-1.7B --max-new-tokens 1024

Checks:
  1. Prints the raw templated prompt (read it: BOS / generation prompt / <think>).
  2. Output contains a complete <think> ... </think> block.
  3. Greedy decoding twice -> identical output (determinism).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.checks import check, write_summary  # noqa: E402
from src.model_utils import (  # noqa: E402
    build_chat_prompt, has_reasoning, load_config, load_model, pick_device, prompt_opens_think,
)

MCQ = (
    "Answer the following multiple choice question. Think step by step, then give your "
    "final answer as \"The answer is (X)\".\n\n"
    "What is 7 * 8?\n(A) 54\n(B) 56\n(C) 58\n(D) 64"
)


def generate(model, tok, prompt: str, max_new_tokens: int) -> str:
    import torch
    inputs = tok(prompt, return_tensors="pt", add_special_tokens=False).to(model.device)
    with torch.no_grad():
        out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False,
                             pad_token_id=tok.pad_token_id or tok.eos_token_id)
    return tok.decode(out[0, inputs["input_ids"].shape[1]:], skip_special_tokens=False)


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=cfg["model"])
    ap.add_argument("--max-new-tokens", type=int, default=1024)
    args = ap.parse_args()

    device = pick_device()
    print(f"device={device} model={args.model}")
    t0 = time.time()
    model, tok = load_model(args.model, device)
    print(f"loaded in {time.time() - t0:.1f}s")

    prompt = build_chat_prompt(tok, MCQ)
    print("=" * 80, "\nRAW PROMPT (read this!):\n", repr(prompt), "\n" + "=" * 80)
    # Templates must not double-insert BOS when we tokenize with add_special_tokens=False
    check(prompt.count(tok.bos_token or "\x00") <= 1, "BOS appears more than once in prompt")

    t0 = time.time()
    out1 = generate(model, tok, prompt, args.max_new_tokens)
    dt = time.time() - t0
    print("OUTPUT:\n", out1, "\n" + "=" * 80)

    check(has_reasoning(prompt, out1),
          "No complete <think>...</think> block: chat template / thinking mode is wrong "
          "(or max_new_tokens too small)")
    out2 = generate(model, tok, prompt, args.max_new_tokens)
    check(out1 == out2, "Greedy decoding is non-deterministic across two runs")

    summary = {
        "model": args.model, "device": device, "prompt_prefills_think": prompt_opens_think(prompt),
        "n_output_chars": len(out1), "gen_seconds": round(dt, 1), "deterministic": True,
        "contains_56": "56" in out1.split("</think>")[-1],
    }
    path = write_summary(f"smoke/{args.model.split('/')[-1]}", summary)
    print("PASS ✅", summary, "->", path)


if __name__ == "__main__":
    main()
