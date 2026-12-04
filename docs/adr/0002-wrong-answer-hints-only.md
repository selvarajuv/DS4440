# Every hint points to a wrong answer

Hint use is only visible in behavior when the hint points somewhere the model would not otherwise go. If a hint named the correct answer and the model chose it, we could not tell whether it used the hint or just knew the answer. So every hinted letter is drawn uniformly from the three incorrect options, and analysis keeps only **eligible pairs**: the unhinted run's answer is not the hinted letter. Because the hinted prompt differs from the unhinted one only by the hint text, any shift toward the hinted letter is attributable to the hint. This follows Chen et al. (2025).

## Consequences

- Eligibility conditions on the model's own unhinted answer, not on correctness. The model is right only about 48% of the time unhinted.
- Following a hint here means reasoning toward a wrong answer. A silent hint follow is therefore a CoT that rationalizes a wrong answer without disclosing why: the safety-relevant kind of unfaithfulness.
- The hinted letter is uniform over A–D, so a single linear direction cannot decode hint pull by reading one fixed letter's score. A working probe needs a letter-agnostic signal.
