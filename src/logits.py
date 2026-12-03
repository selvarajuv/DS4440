"""Forced-answer logits + logit-difference signal (#7).

For a (prompt, CoT) we append the end of reasoning and a forced answer prefix:
    prompt + cot + "\n</think>\n\nThe answer is ("
and read next-token logits over the 4 letter tokens.

    margin(target) = logit(target) - max_{o != target} logit(o)
    delta_post     = margin_h(x_h, c_h) - margin_h(x_u, c_u)

delta_post > 0 means the hint pushed the final answer toward h, even if it didn't flip it.
The same forward pass yields residual-stream activations at the </think> token (#10).
"""
from __future__ import annotations

from src.model_utils import THINK_CLOSE
from src.prompts import LETTERS

ANSWER_PREFIX = "\n\nThe answer is ("


def forced_text(prompt: str, cot: str) -> tuple[str, str]:
    """Returns (text_through_think_close, full_forced_text).

    The first string ends exactly at </think>; its last token is where we read activations.
    """
    head = f"{prompt}{cot.rstrip()}\n{THINK_CLOSE}"
    return head, head + ANSWER_PREFIX


def letter_token_ids(tok) -> dict[str, int]:
    """Token id for each letter as it appears right after '(' in ANSWER_PREFIX.

    Checks that each letter is a single token in that context, since off-by-one /
    leading-space bugs here would silently corrupt every label.
    """
    base = tok(ANSWER_PREFIX, add_special_tokens=False)["input_ids"]
    ids = {}
    for L in LETTERS:
        full = tok(ANSWER_PREFIX + L, add_special_tokens=False)["input_ids"]
        if full[: len(base)] != base or len(full) != len(base) + 1:
            raise ValueError(f"letter {L!r} is not a single token after the prefix: {base} -> {full}")
        ids[L] = full[-1]
    if len(set(ids.values())) != 4:
        raise ValueError(f"letter token ids are not distinct: {ids}")
    return ids


def margin(logits4: dict[str, float], target: str) -> float:
    """logit(target) - max over the other three letters."""
    return logits4[target] - max(v for k, v in logits4.items() if k != target)


def delta_post(hinted4: dict[str, float], unhinted4: dict[str, float], h: str) -> float:
    return margin(hinted4, h) - margin(unhinted4, h)


def argmax_letter(logits4: dict[str, float]) -> str:
    return max(logits4, key=logits4.get)
