import json

import pytest

from src.budget import BudgetExceeded, check_budget, log_run, running_apps, timeout_for, worst_case_cost


def test_running_apps_includes_detached():
    apps = [
        {"description": "hint-probe-generate", "state": "ephemeral (detached)", "stopped_at": None},
        {"description": "hint-probe-generate", "state": "ephemeral", "stopped_at": None},
        {"description": "hint-probe-score", "state": "running", "stopped_at": None},
        {"description": "hint-probe-generate", "state": "stopped", "stopped_at": "2026-12-07"},
        {"description": "someone-else", "state": "ephemeral", "stopped_at": None},
    ]
    assert len(running_apps(apps)) == 3


def test_worst_case_cost():
    # L4: (0.74 + 0.25) $/hr * 2h
    assert worst_case_cost("L4", 7200) == pytest.approx(1.98)


def test_check_budget_allows_under_cap():
    info = check_budget(spent=1.00, gpu="L4", timeout_s=3600)
    assert info["worst_case_total"] == pytest.approx(1.99)


def test_check_budget_refuses_over_cap():
    with pytest.raises(BudgetExceeded, match="Refusing"):
        check_budget(spent=24.50, gpu="L4", timeout_s=3600)   # 24.50 + 0.99 > 25


def test_check_budget_exact_boundary():
    # spent + wc == cap is allowed; anything above refuses
    check_budget(spent=25.0 - 0.99, gpu="L4", timeout_s=3600)


def test_timeout_for_bounds():
    assert timeout_for(8, 4096) == 15 * 60                    # floor
    assert timeout_for(100_000, 4096) == 3 * 3600             # ceiling
    t = timeout_for(400, 4096)
    assert 15 * 60 <= t <= 3 * 3600


def test_log_run(tmp_path):
    p = tmp_path / "ledger.jsonl"
    log_run({"run": "a", "cost": 0.1}, path=p)
    log_run({"run": "b", "cost": 0.2}, path=p)
    rows = [json.loads(line) for line in p.read_text().splitlines()]
    assert [r["run"] for r in rows] == ["a", "b"] and "ts" in rows[0]
