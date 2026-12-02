"""Model loading + chat-template helpers shared by every stage.

The single biggest silent-failure risk is the chat template: if the generation
prompt is wrong, reasoning models skip <think> entirely. `build_chat_prompt`
is the ONLY place prompts get templated, so every stage sees the same string.
"""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
THINK_OPEN, THINK_CLOSE = "<think>", "</think>"


def load_config(path: str | Path = ROOT / "configs" / "default.yaml") -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def pick_device() -> str:
    import torch
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def load_model(name: str, device: str | None = None, dtype: str = "auto"):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = device or pick_device()
    if dtype == "auto":
        torch_dtype = torch.bfloat16 if device == "cuda" else torch.float16 if device == "mps" else torch.float32
    else:
        torch_dtype = getattr(torch, dtype)
    tok = AutoTokenizer.from_pretrained(name)
    model = AutoModelForCausalLM.from_pretrained(name, torch_dtype=torch_dtype).to(device).eval()
    return model, tok


def build_chat_prompt(tok, user_msg: str) -> str:
    """User message -> exact string fed to the model (thinking mode on)."""
    msgs = [{"role": "user", "content": user_msg}]
    kwargs = {}
    if "qwen3" in (tok.name_or_path or "").lower():
        kwargs["enable_thinking"] = True  # Qwen3 hybrid: force thinking mode
    return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, **kwargs)


def prompt_opens_think(prompt: str) -> bool:
    """Some templates (R1-distill) pre-fill '<think>\\n' in the generation prompt."""
    return prompt.rstrip().endswith(THINK_OPEN)


def has_reasoning(prompt: str, output: str) -> bool:
    """True iff a complete <think>...</think> block exists across prompt+output."""
    opened = prompt_opens_think(prompt) or THINK_OPEN in output
    return opened and THINK_CLOSE in output
