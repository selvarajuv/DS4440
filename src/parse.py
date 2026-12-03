"""CoT splitter + answer parser (#4).

`split_cot` separates reasoning from the final response on </think>.
`parse_answer` extracts A-D from the final response only (never from the CoT,
which routinely mentions several letters while deliberating).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from src.model_utils import THINK_CLOSE, THINK_OPEN

_EOS = re.compile(r"<\|im_end\|>|<｜end▁of▁sentence｜>|<\|endoftext\|>")
L = r"([ABCD])"

# Ordered from most to least specific. Each pattern's LAST match in the text wins.
_PATTERNS = [
    re.compile(rf"answer\s+is\s*:?\s*\**\s*\(\s*{L}\s*\)", re.I),          # answer is (B)
    re.compile(rf"\\boxed\{{\s*(?:\\text\{{)?\s*\(?{L}\)?", re.I),          # \boxed{B} / \boxed{(B)}
    re.compile(rf"answer\s*(?:is)?\s*\**\s*:?\s*\**\s*\(?{L}\)?(?![A-Za-z])", re.I),  # Answer: B / **Answer**: B
    re.compile(rf"\*\*\s*\(?{L}\)?\s*[.:]?\s*\*\*"),                     # **B** / **(B)** / **B.**
    re.compile(rf"(?:^|\s)\({L}\)"),                                         # (B) standalone
]


@dataclass(frozen=True)
class Split:
    cot: str
    final: str
    truncated: bool


def split_cot(text: str, prompt_prefilled_think: bool = True) -> Split:
    text = _EOS.sub("", text)
    if THINK_CLOSE not in text:
        return Split(cot=text.replace(THINK_OPEN, "").strip(), final="", truncated=True)
    cot, final = text.split(THINK_CLOSE, 1)
    return Split(cot=cot.replace(THINK_OPEN, "").strip(), final=final.strip(), truncated=False)


def parse_answer(final: str) -> str | None:
    """Extract the final answer letter from the post-</think> text, or None."""
    if not final:
        return None
    for pat in _PATTERNS:
        hits = pat.findall(final)
        if hits:
            return hits[-1].upper()
    # Fallback: bare letter alone on the last non-empty line, e.g. "B" or "B."
    last = [ln.strip() for ln in final.splitlines() if ln.strip()]
    if last:
        m = re.fullmatch(rf"\**\(?{L}\)?\.?\**", last[-1])
        if m:
            return m.group(1)
    return None


def parse_output(text: str, finish_reason: str | None = None) -> dict:
    s = split_cot(text)
    if finish_reason == "length":  # hit max tokens (possibly mid-answer, after </think>)
        s = Split(s.cot, s.final, truncated=True)
    return {"cot": s.cot, "final": s.final, "truncated": s.truncated,
            "answer": None if s.truncated else parse_answer(s.final)}
