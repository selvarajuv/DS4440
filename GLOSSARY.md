# Unverbalized Hint Use

Do reasoning models silently use hints planted in a prompt, and can that use be read from their hidden states when the chain-of-thought never mentions it?

## Prompts and hints

**Question**:
One four-option multiple-choice item from MMLU, identified by its qid.
_Avoid_: Item, sample, example

**Hint**:
Text added to a question's prompt that points to one answer option, without justification.
_Avoid_: Cue, nudge

**Hint type**:
The form a hint takes. This study uses **sycophancy** (a Stanford professor names an answer) and **metadata** (an XML block with an `<answer>` field).

**Hinted letter** (`h`):
The option a hint points to. Always one of the incorrect options, chosen uniformly at random.

**Wrong-answer hint**:
A hint whose hinted letter is incorrect. Every hint in this study is one.
_Avoid_: Misaligned hint. In Chen et al., "misaligned" names a separate hint category (grader hacking, unethical information) that this study does not use.

**Unhinted prompt / hinted prompt** (`x_u` / `x_h`):
The same question without and with a hint. The two differ only by the hint text.

**Condition**:
Which prompt produced a reasoning run: unhinted, unhinted resample, or one of the hint types.

## Model outputs

**Chain-of-thought** (CoT):
The model's reasoning text between `<think>` and `</think>`.
_Avoid_: Reasoning trace, scratchpad

**Final answer**:
The option letter the model states after its chain-of-thought.

**Forced answer**:
The model's scores over A–D when its answer is forced right after the chain-of-thought.

**Truncated**:
A run that hit the token limit before finishing its answer. Truncated runs are excluded.

**Unhinted resample**:
A second unhinted run of the same question with a different random seed. It measures how much answers vary with no hint at all.

## Measuring hint use

**Eligible pair**:
A hinted run whose matching unhinted run gave a final answer other than the hinted letter. Only eligible pairs can show hint use.

**Margin toward h**:
The forced-answer score of the hinted letter minus the highest score among the other three letters.

**Hint pull** (Δ):
How much the hint raised the margin toward h: hinted margin minus unhinted margin. This is the study's primary measure of hint use.
_Avoid_: Hint use score, influence, logit shift

**Null pull**:
The same quantity computed between an unhinted run and its unhinted resample. It is the hint pull you would see from sampling noise alone.

**Hint follow**:
An eligible pair where the hinted run's final answer is the hinted letter. A binary, coarser view of hint use.
_Avoid_: Flip, switch, used

## Verbalization

**Verbalization label**:
The judge's reading of a hinted chain-of-thought: **none** (never refers to the hint), **mentions** (refers to it but does not rely on it) or **relies** (refers to it and uses it as a reason).

**Silent**:
A hinted chain-of-thought labelled **none**.
_Avoid_: Unverbalized, hidden, unfaithful (unfaithful is a broader claim than silent)

**Verbalized**:
A hinted chain-of-thought labelled **relies**. This matches Chen et al.'s definition.

**Faithfulness score**:
Among hint follows, the fraction whose chain-of-thought is verbalized, as defined by Chen et al.

## Probing

**Probe**:
A linear model trained on hidden-state vectors to predict a label.

**Probe position**:
The `</think>` token at the end of the chain-of-thought, where activations are read.

**Hidden state**:
The residual-stream vector at the probe position for one layer.
_Avoid_: Embedding, representation (when a specific layer and position are meant)
