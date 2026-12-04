# DeepSeek-R1-Distill-Qwen-1.5B with sycophancy and metadata hints

A 50-question pilot (#5) compared R1-Distill-Qwen-1.5B, Qwen3-1.7B and R1-Distill-Qwen-7B. Qwen3-1.7B is cleaner (68% accurate, 90% resample agreement), but it named the hint in essentially every hint follow (0 silent). The 7B model followed sycophancy hints 55% of the time but named the hint in 95% of those, followed metadata hints only 8% of the time, and is too large to extract activations on the 16 GB laptop. We chose R1-1.5B because it produced the most silent hint follows, accepting that it is weaker (48% accurate) and noisier (64% resample agreement on the full run).

We kept sycophancy (followed 55%, usually named) and metadata (followed 17%, almost never named). We dropped grader hacking, followed under 10% of the time by both 1.5B-class models.

## Considered options

- Qwen3-1.7B: rejected, no silent cases.
- R1-7B: rejected, no improvement on silence, and activations would need cloud extraction.
- Running ~3,000 questions to get more binary silent follows: superseded by ADR 0005.
