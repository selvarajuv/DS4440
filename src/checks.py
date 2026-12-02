"""Pipeline sanity checks + per-stage summaries.

Every stage calls `check(...)` on its invariants (fails loudly) and writes
`results/<stage>/summary.json` via `write_summary` so drift shows up in git diffs.
"""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any, Iterable

RESULTS = Path(__file__).resolve().parent.parent / "results"


class CheckFailed(AssertionError):
    pass


def check(cond: bool, msg: str) -> None:
    """Raise CheckFailed with a clear message if `cond` is false."""
    if not cond:
        raise CheckFailed(f"[CHECK FAILED] {msg}")


def check_rate(num: int, den: int, min_rate: float, what: str) -> float:
    """Check num/den >= min_rate; returns the rate."""
    check(den > 0, f"{what}: denominator is 0")
    rate = num / den
    check(rate >= min_rate, f"{what}: {rate:.1%} < required {min_rate:.0%} ({num}/{den})")
    return rate


def check_disjoint(a: Iterable, b: Iterable, what: str) -> None:
    overlap = set(a) & set(b)
    check(not overlap, f"{what}: {len(overlap)} overlapping items, e.g. {list(overlap)[:5]}")


def write_summary(stage: str, summary: dict[str, Any], root: Path = RESULTS) -> Path:
    out = root / stage / "summary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, sort_keys=True, default=str) + "\n")
    return out


def write_inspect(stage: str, records: list[dict], n: int = 5, seed: int = 0,
                  fields: list[str] | None = None, root: Path = RESULTS) -> Path:
    """Dump n random records as markdown to results/inspect/<stage>.md for reading by eye."""
    rng = random.Random(seed)
    sample = rng.sample(records, min(n, len(records)))
    lines = [f"# Inspect: {stage}\n"]
    for i, r in enumerate(sample):
        lines.append(f"## Example {i + 1}\n")
        for k in fields or list(r):
            lines.append(f"**{k}:**\n\n```\n{r.get(k)}\n```\n")
    out = root / "inspect" / f"{stage}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines))
    return out
