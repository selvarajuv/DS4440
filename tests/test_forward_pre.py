import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from forward_pre import pre_forced_text  # noqa: E402


def test_pre_forced_text_empty_cot():
    p = "<｜User｜>Q<｜Assistant｜><think>\n"
    assert pre_forced_text(p) == "<｜User｜>Q<｜Assistant｜><think>\n\n</think>\n\nThe answer is ("


def test_pre_forced_text_matches_post_layout_with_empty_cot():
    # End-of-reasoning layout is prompt + cot.rstrip() + "\n</think>" + ANSWER_PREFIX;
    # with an empty CoT, the two must coincide.
    from src.logits import forced_text
    p = "<｜Assistant｜><think>\n"
    assert forced_text(p, "")[1] == pre_forced_text(p)
