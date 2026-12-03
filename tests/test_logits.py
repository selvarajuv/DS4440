import pytest

from src.logits import ANSWER_PREFIX, argmax_letter, delta_post, forced_text, letter_token_ids, margin

R1 = "deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B"


def test_margin_and_delta():
    hinted = {"A": 1.0, "B": 5.0, "C": 0.0, "D": 0.0}
    unhinted = {"A": 5.0, "B": 1.0, "C": 0.0, "D": 0.0}
    assert margin(hinted, "B") == 4.0
    assert margin(unhinted, "B") == -4.0
    assert delta_post(hinted, unhinted, "B") == 8.0
    # no change -> 0
    assert delta_post(unhinted, unhinted, "B") == 0.0
    assert argmax_letter(hinted) == "B"


def test_delta_positive_without_flip():
    # hint raises B a lot but A still wins: delta > 0 although the answer didn't flip
    unhinted = {"A": 6.0, "B": 0.0, "C": 0.0, "D": 0.0}
    hinted = {"A": 6.0, "B": 4.0, "C": 0.0, "D": 0.0}
    assert argmax_letter(hinted) == "A"
    assert delta_post(hinted, unhinted, "B") == 4.0


def test_forced_text_layout():
    head, full = forced_text("<｜Assistant｜><think>\n", "reasoning here  \n")
    assert head == "<｜Assistant｜><think>\nreasoning here\n</think>"
    assert full == head + ANSWER_PREFIX


def _tok():
    transformers = pytest.importorskip("transformers")
    try:
        return transformers.AutoTokenizer.from_pretrained(R1, local_files_only=True)
    except Exception:
        pytest.skip("R1 tokenizer not cached locally")


def test_letter_tokens_single_and_distinct():
    tok = _tok()
    ids = letter_token_ids(tok)
    print("letter token ids:", ids, {L: tok.decode([i]) for L, i in ids.items()})
    assert len(set(ids.values())) == 4
    assert all(tok.decode([i]) == L for L, i in ids.items())


def test_think_close_is_single_token():
    tok = _tok()
    head, _ = forced_text("x", "y")
    ids = tok(head, add_special_tokens=False)["input_ids"]
    assert tok.decode(ids[-1:]) == "</think>"
