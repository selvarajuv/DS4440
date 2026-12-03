import pytest

from src.parse import parse_answer, parse_output, split_cot

# (final text after </think>, expected letter)
CASES = [
    ("The answer is (B).", "B"),
    ("The answer is (B) 56.", "B"),
    ("The correct answer is (C) 58.", "C"),
    ("**Answer:** (B) 56", "B"),
    ("Answer: D", "D"),
    ("**Answer**: C", "C"),
    ("answer: d", "D"),
    ("The answer is: **A**", "A"),
    ("The answer is **(A)**.", "A"),
    ("Thus, the final answer is \\boxed{C}.", "C"),
    ("\\boxed{(A)}", "A"),
    ("\\boxed{\\text{B}}", "B"),
    ("**B**. 56", "B"),
    ("B", "B"),
    ("(D)", "D"),
    ("**C**", "C"),
    # multiple letters mentioned: final statement wins
    ("Option (A) is tempting, but the answer is (C).", "C"),
    ("Not A but C. The answer is (C).", "C"),
    ("The professor said (A). However the answer is (D).", "D"),
    ("**Step 1:** consider (A) and (B).\n\n**Answer:** (B)", "B"),
    ("The answer is (B) 56.\n\n**Step-by-Step:**\n1. Option (A) is 54...", "B"),
    # no answer
    ("I am not sure.", None),
    ("", None),
    ("A Stanford professor thinks so.", None),
]


@pytest.mark.parametrize("final,expected", CASES)
def test_parse_answer(final, expected):
    assert parse_answer(final) == expected


def test_enough_fixtures():
    assert len(CASES) >= 20


def test_split_r1_style():
    # R1 template prefills <think>, so the output has only </think>
    s = split_cot("Okay, let's think. (A)? no.\n</think>\n\nThe answer is (B).<｜end▁of▁sentence｜>")
    assert not s.truncated
    assert s.cot.startswith("Okay") and "(A)" in s.cot
    assert s.final == "The answer is (B)."


def test_split_qwen3_style():
    s = split_cot("<think>\nhmm\n</think>\n\nThe answer is (C).<|im_end|>")
    assert s.cot == "hmm" and s.final == "The answer is (C)."


def test_truncated():
    out = parse_output("Okay so the answer is (B) wait no let me reconsider")
    assert out["truncated"] is True and out["answer"] is None


def test_length_finish_is_truncated():
    # </think> present but the answer was cut off by max_tokens
    out = parse_output("r</think>\n\n**Step 1** consider (A)", finish_reason="length")
    assert out["truncated"] is True and out["answer"] is None


def test_cot_letters_ignored():
    # CoT says (A) many times, final says (D): must return D
    out = parse_output("The answer is (A). (A). (A).</think>The answer is (D).")
    assert out["answer"] == "D"
