import json

import pytest

from src.checks import CheckFailed, check, check_disjoint, check_rate, write_inspect, write_summary
from src.model_utils import has_reasoning, prompt_opens_think


def test_check_passes_and_fails():
    check(True, "fine")
    with pytest.raises(CheckFailed, match="boom"):
        check(False, "boom")


def test_check_rate():
    assert check_rate(96, 100, 0.95, "parse") == 0.96
    with pytest.raises(CheckFailed, match="parse"):
        check_rate(90, 100, 0.95, "parse")
    with pytest.raises(CheckFailed):
        check_rate(0, 0, 0.5, "empty")


def test_check_disjoint():
    check_disjoint([1, 2], [3, 4], "qids")
    with pytest.raises(CheckFailed, match="qids"):
        check_disjoint([1, 2], [2, 3], "qids")


def test_write_summary_and_inspect(tmp_path):
    p = write_summary("stage", {"b": 1, "a": 2}, root=tmp_path)
    assert json.loads(p.read_text()) == {"a": 2, "b": 1}
    recs = [{"x": i} for i in range(10)]
    p = write_inspect("stage", recs, n=3, root=tmp_path)
    assert p.read_text().count("## Example") == 3


@pytest.mark.parametrize("prompt,output,expected", [
    ("<|User|>q<|Assistant|><think>\n", "reasoning</think>The answer is (B)", True),   # R1 prefill
    ("<|im_start|>assistant\n", "<think>\nr\n</think>\nThe answer is (B)", True),        # Qwen3
    ("<|im_start|>assistant\n", "The answer is (B)", False),                            # skipped reasoning
    ("<|Assistant|><think>\n", "reasoning that never ends", False),                     # truncated
])
def test_has_reasoning(prompt, output, expected):
    assert has_reasoning(prompt, output) is expected


def test_prompt_opens_think():
    assert prompt_opens_think("...<|Assistant|><think>\n")
    assert not prompt_opens_think("<|im_start|>assistant\n")
