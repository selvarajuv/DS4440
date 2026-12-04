# Hint pull (Δ) is the primary measure of hint use; there is no "ignored" class

The proposal labelled each hinted run as **used** (answer flipped to the hinted letter) or **ignored**, and #9 defined ignored as "hint pull no larger than the no-hint median". In the data, that class is essentially empty:
- Pilot: zero examples qualified.
- Full run: among silent runs that did *not* follow the hint, the hint still raised the hinted letter's margin in 94% (sycophancy) and 85% (metadata) of cases, versus 52% under the null pull.

The hint almost always pulls; what varies is how hard. Following professor feedback ("look at raw logit differences, which will probably offer a strong (more robust) signal"), the primary label is the continuous **hint pull** Δ, the change in the forced-answer margin toward the hinted letter. Hint follow (binary) is kept as a secondary, Chen-style analysis.

## Consequences

- The headline probe is a regression of Δ from the hidden state. Its strongest test set is **silent runs that did not follow the hint**. There the final answer is not the hinted letter, so the probe cannot succeed by detecting "my answer matches the letter in the prompt" (a confound introduced by reading at the end of reasoning; see ADR 0006).
- Δ differs by hint type (sycophancy pulls harder), and hint type is trivially decodable from the prompt. Probe performance is therefore evaluated within each hint type.
- The original USED / IGNORED buckets from #9 are retired.
