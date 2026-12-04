# Read activations at the end of reasoning (the `</think>` token)

We probe the residual stream at the `</think>` token, after the chain-of-thought and before the final answer. The alternative was the last prompt token, before any reasoning. A positive result there would be more striking ("the model decided before reasoning"), but it is less likely to work. With one week we chose the position most likely to give a usable result.

## Consequences

By this point the hidden state already encodes the upcoming answer, and the hinted letter is in the prompt. A probe for "followed the hint" could therefore just detect "my answer equals the hinted letter". ADR 0005's evaluation on silent runs that did not follow the hint is designed to rule this out.
