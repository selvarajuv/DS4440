"""Modal spend guard: never let this project exceed the $30/month free credit.

Before every GPU run:
  spent      = month-to-date metered cost (from `modal billing summary --json`)
  worst_case = timeout_hours * (GPU $/hr + CPU/mem overhead)
  refuse if spent + worst_case > CAP   (CAP = $25, leaving a $5 buffer under $30)

The function's Modal `timeout` is the hard ceiling on GPU time, so worst_case is
a true upper bound per run. After each run we log before/after spend to
results/budget/ledger.jsonl.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

CREDIT = 30.00
CAP = 25.00                      # hard stop, $5 safety buffer under the credit
GPU_RATES = {"T4": 0.54, "L4": 0.74, "A10G": 0.99, "L40S": 1.99, "A100-40GB": 2.19, "A100-80GB": 2.69}
OVERHEAD_PER_HR = 0.25           # CPU + RAM for the container (generous upper bound)
LEDGER = Path(__file__).resolve().parent.parent / "results" / "budget" / "ledger.jsonl"


class BudgetExceeded(RuntimeError):
    pass


def month_to_date_spend(modal_bin: str = "modal") -> float:
    """Metered cost (pre-credit) for the current month, in USD."""
    out = subprocess.run([modal_bin, "billing", "summary", "--json"], capture_output=True,
                         text=True, check=True, timeout=60)
    return float(json.loads(out.stdout)["metered_cost"])


def worst_case_cost(gpu: str, timeout_s: int) -> float:
    return (GPU_RATES[gpu] + OVERHEAD_PER_HR) * timeout_s / 3600


def check_budget(spent: float, gpu: str, timeout_s: int, cap: float = CAP) -> dict:
    wc = worst_case_cost(gpu, timeout_s)
    info = {"spent": round(spent, 2), "worst_case_run": round(wc, 2),
            "worst_case_total": round(spent + wc, 2), "cap": cap, "credit": CREDIT}
    if spent + wc > cap:
        raise BudgetExceeded(
            f"Refusing to launch: spent ${spent:.2f} + worst-case ${wc:.2f} "
            f"({gpu}, {timeout_s / 3600:.2f}h timeout) = ${spent + wc:.2f} > cap ${cap:.2f}")
    return info


def in_flight_worst_case(modal_bin: str = "modal") -> float:
    """Worst-case remaining cost of OUR apps still running on Modal (concurrent runs).

    Conservative: counts each running hint-probe app at the max per-run timeout and L4 rate.
    """
    out = subprocess.run([modal_bin, "app", "list", "--json"], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        return 0.0
    return len(running_apps(json.loads(out.stdout or "[]"))) * worst_case_cost("L4", 3 * 3600)


def running_apps(apps: list[dict]) -> list[dict]:
    """Our apps that have not stopped. Matches on stopped_at / 'stopped', not an allow-list of
    states: Modal reports detached runs as 'ephemeral (detached)', which an exact match missed."""
    def get(a, k):
        return a.get(k, a.get(k.capitalize()))
    return [a for a in apps if str(get(a, "description") or "").startswith("hint-probe")
            and get(a, "stopped_at") is None and "stopped" not in str(get(a, "state") or "").lower()]


def log_run(entry: dict, path: Path = LEDGER) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **entry}) + "\n")


def timeout_for(n_jobs: int, max_new_tokens: int, tok_per_s_aggregate: float = 800.0,
                startup_s: int = 600, safety: float = 2.0, max_s: int = 3 * 3600) -> int:
    """GPU timeout sized to the job: worst case every generation hits max tokens.

    800 tok/s aggregate is a conservative vLLM throughput for a ~1.5B model on an L4;
    the 2x safety factor covers slow batches. Clamped to max_s.
    """
    est = startup_s + safety * n_jobs * max_new_tokens / tok_per_s_aggregate
    return int(min(max(est, 15 * 60), max_s))
