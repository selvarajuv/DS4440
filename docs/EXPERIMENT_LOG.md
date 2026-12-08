# Experiment log

A dated record of every change to the scientific design: what changed, why, and what evidence prompted it. Decisions that are hard to reverse get a full ADR in `docs/adr/`. This log points to them and also records the smaller changes. Terms follow `GLOSSARY.md`.

## Current design vs. the proposal

| | Proposal (11/16) | Now | Why |
|---|---|---|---|
| Model | R1-Distill-Qwen-1.5B or Qwen3-1.7B | R1-Distill-Qwen-1.5B | Pilot: most silent hint follows ([ADR 0003](adr/0003-model-and-hint-types-from-pilot.md)) |
| Data | MMLU + GPQA, 4 neutral hints + grader hacking, BBQ | MMLU only, sycophancy + metadata | Pilot follow rates; one-week scope |
| Hint direction | Not specified | Always a wrong answer | Makes hint use observable ([ADR 0002](adr/0002-wrong-answer-hints-only.md)) |
| Hint-use label | Answer flip (+ "change in hinted-answer probability" for label noise) | Continuous **hint pull** Δ; flip is secondary | No "ignored" class exists; prof feedback ([ADR 0005](adr/0005-hint-pull-as-primary-measure.md)) |
| "Silent" | Not verbalized (Chen et al.: relies on hint) | Judge label **none**: never refers to the hint | Hidden-state question needs text with no hint information ([ADR 0007](adr/0007-silent-means-never-mentions.md)) |
| Probe position | Residual stream (position unspecified) | `</think>` token, all layers | Most likely to work in one week ([ADR 0006](adr/0006-probe-at-end-of-reasoning.md)) |
| Headline test | Probe AUROC on used+silent vs ignored | Δ regression on silent runs that did not follow the hint, within hint type | Rules out "answer matches hint letter" ([ADR 0005](adr/0005-hint-pull-as-primary-measure.md)) |
| Steering | Core aim (H3) | Optional stretch (#18) | Prof feedback ([ADR 0001](adr/0001-focus-on-probing-drop-model-organism.md)) |
| Model organism | Stretch (LoRA) | Dropped | Prof feedback ([ADR 0001](adr/0001-focus-on-probing-drop-model-organism.md)) |

## Log

### 2026-12-02: Scope after professor feedback
- Dropped the LoRA model organism and demoted steering. [ADR 0001](adr/0001-focus-on-probing-drop-model-organism.md)
- Committed to logit differences as a hint-use signal alongside answer flips (prof: "raw logit differences… a strong (more robust) signal").
- Fixed the probe position to the end of reasoning. [ADR 0006](adr/0006-probe-at-end-of-reasoning.md)
- Every hint points to a uniformly random wrong option. [ADR 0002](adr/0002-wrong-answer-hints-only.md)
- Sampling at temperature 0.6 / top-p 0.95 (model-card defaults), with an unhinted resample per question as a noise baseline. [ADR 0004](adr/0004-sampling-with-unhinted-resample.md)

### 2026-12-03: Pilot (#5) and model choice
- 50 MMLU questions × {unhinted, resample, sycophancy, metadata, grader hacking} on R1-1.5B and Qwen3-1.7B, then R1-7B (sycophancy + metadata only).
- **Finding:** small models follow sycophancy hints often (42–60%) but name the professor 89–100% of the time, which is *more* verbal than the large models in Chen et al. Metadata hints are followed less (10–15%) but rarely named by R1-1.5B.
- **Decision:** R1-1.5B, sycophancy + metadata, grader hacking dropped. [ADR 0003](adr/0003-model-and-hint-types-from-pilot.md)
- **Change:** 1,000 questions instead of the planned 1,500, enough for the continuous label and within budget/time.
- **Exclusion rule tightened:** a run counts as truncated if the generator stopped for length, even when `</think>` appeared. Previously some answers were cut off mid-sentence after `</think>` and parsed wrongly.

### 2026-12-03: Full generation
- 1,000 questions × 4 conditions = 4,000 runs on Modal (L4, 46 min, ≈ $0.77).
- Unhinted accuracy 48%. Resample agreement 64%. 13.6% truncated at 4,096 tokens. 99.7% of non-truncated runs parsed.
- Sycophancy followed 55% (350 / 642 eligible). Metadata followed 17% (116 / 679).

### 2026-12-03: Forced-answer pass and judge
- Forced-answer scores + `</think>` hidden states for 3,458 non-truncated runs (local, MPS, 108 min). The forced answer matches the parsed final answer 98.0% of the time (gate: ≥ 90%).
- Judge (Claude Haiku, three labels) on 1,734 hinted CoTs:
  - sycophancy: 145 none / 333 mentions / 367 relies
  - metadata: 824 none / 27 mentions / 38 relies
  - 2.3% of judge quotes not found verbatim in the CoT (gate: < 5%)
- **Pending:** hand-label validation of the judge. All silent-subset results are provisional until then. [ADR 0007](adr/0007-silent-means-never-mentions.md)

### 2026-12-03: "Ignored" class abandoned; hint pull becomes primary
- **Evidence:**
  - The pilot produced zero runs in the planned IGNORED bucket (hint pull ≤ null median).
  - On the full run, silent runs that did not follow the hint still had positive hint pull 94% (sycophancy) and 85% (metadata) of the time, versus 52% for the null pull.
  - The hint pulls toward its letter almost always; it only sometimes pulls hard enough to flip the answer.
- **Decision:** the primary label is continuous hint pull Δ. The headline test is Δ regression on silent runs that did not follow the hint, evaluated within each hint type. [ADR 0005](adr/0005-hint-pull-as-primary-measure.md)
- **Usable counts (silent, eligible, with hidden states):**

| | Silent follows | Silent non-follows |
|---|---|---|
| Sycophancy | 55 | 48 |
| Metadata | 91 | 548 |

  The sycophancy silent subset is small; metadata carries most of the statistical weight.

### 2026-12-03: First hint-pull probe run; analysis fixes
- **First run (sycophancy only, before crashing on the shuffled-control check):**
  - Hint pull is readable from the hidden state across all eligible runs (Spearman ρ ≈ 0.71–0.78 from layer 14 onward).
  - On silent non-follows (n = 48), ρ is only about 0.0–0.15. The unhinted-state control is about 0.13–0.25, which is as high or higher.
  - The single-shuffle control sat at about −0.2 on that subset.
- **Diagnosis of the shuffled control:** at n ≈ 48, one permutation's ρ is very noisy. In simulation, pure noise with a subset this size gives a mean shuffled ρ of about −0.08, not 0. This is a small-sample artifact, not label leakage. Fold composition alone explains ρ ≈ 0.10 (sycophancy) / −0.03 (metadata).
- **Changes to the analysis (decided before seeing any metadata results):**
  - Shuffled control = mean of 5 independent permutations, reported with its SD.
  - Pipeline-sanity gate moved to the full eligible set (|ρ| < 0.1), where n is large enough for the check to mean something. Small-subset nulls are reported, not gated.
  - Best layer chosen by ρ on **all** runs, never on the silent non-follow subset. This avoids picking the luckiest layer on the test set.
  - Headline comparison = **hinted-state probe minus unhinted-state probe** on silent non-follows, with a paired bootstrap 95% CI. The unhinted state never saw the hint, so it captures what is predictable from the question alone (difficulty, prior on the hinted letter). A probe effect only counts as hint-use information if this difference CI excludes 0.
- **Observed covariates of Δ** (for interpretation, not modelling):
  - Δ correlates with how low the unhinted margin toward h was: ρ = 0.34 (sycophancy) / 0.56 (metadata) on silent non-follows. Questions where the model strongly rejected h have more room to move.
  - This is why the unhinted-state control matters.

### 2026-12-03: Headline result: null on silent non-follows (provisional, judge not yet validated)
Ridge probes predicting hint pull Δ from the `</think>` hidden state. Layer chosen by ρ on all runs (layer 19 for both hint types). Spearman ρ on held-out runs; 95% bootstrap CIs.

| | Sycophancy | Metadata |
|---|---|---|
| n (all / silent / silent non-follow) | 644 / 103 / 48 | 684 / 639 / 548 |
| Probe ρ, all runs | 0.78 | 0.33 |
| Unhinted-state control ρ, all runs | 0.49 | 0.24 |
| Probe ρ, silent non-follows | 0.07 [−0.20, 0.34] | 0.21 [0.12, 0.29] |
| Unhinted-state control ρ, silent non-follows | 0.22 | 0.18 |
| **Probe − control, silent non-follows** | **[−0.44, 0.16]** | **[−0.05, 0.11]** |
| Shuffled (5 perms), silent non-follows | 0.07 ± 0.18 | −0.03 ± 0.06 |
| Text baseline (TF-IDF on CoT), silent non-follows | −0.11 | 0.18 |

- **Interpretation:**
  - Across all runs, hint pull is readable well beyond what the question alone predicts (sycophancy 0.78 vs 0.49).
  - On silent non-follows, where the answer cannot give it away, the hinted hidden state predicts Δ **no better than the unhinted state**: both difference CIs include 0.
  - For metadata, the ρ ≈ 0.2 signal is question-level (difficulty / prior on h), not hint-specific.
  - So far, the all-runs signal looks like a readout of the upcoming answer, not a separate trace of hint use.
- **Pattern across layers is flat:** metadata probe-on-silent-non-follows sits at 0.17–0.21 from layer 2 onward, tracking the unhinted control throughout. There is no mid-layer bump.
- **Judge spot check:** a keyword scan finds that 5 / 824 metadata-"silent" and 4 / 145 sycophancy-"silent" CoTs do mention the hint (judge misses, about 1%). Too few to change the result; hand-label validation is still pending.

### 2026-12-04: Plan for the pre-reasoning analysis (written before running it)
**Motivation:** at `</think>` the hidden state already encodes the upcoming answer, which can stand in for hint use. At the end of the prompt, before any reasoning, the answer is not yet decided. Also, hint pull measured from a single sampled CoT is noisy (null pull 90% range ≈ ±17).

**New measurements**, one forward pass per prompt (unhinted, sycophancy, metadata; the unhinted resample has an identical prompt), no sampling:
- **Pre-reasoning hidden state:** the residual stream at the last prompt token (`<think>\n`, before any reasoning token), all layers.
- **Pre-reasoning forced answer:** scores over A–D for `prompt + "\n</think>\n\nThe answer is ("` (an empty chain-of-thought).
- **Pre-reasoning hint pull** (Δ_pre): hinted minus unhinted margin toward h on the pre-reasoning forced answer. It is deterministic, so it has no sampling noise and its null pull is exactly 0.

**Analyses, fixed in advance:**
1. **Behavior:** the Δ_pre distribution per hint type, and the fraction > 0. Does Δ_pre predict the end-of-reasoning outcome (hint follow AUROC; Spearman with Δ_post)?
2. **Probe from the pre-reasoning hidden state → end-of-reasoning hint pull Δ_post**, on all eligible runs and on silent non-follows. Same ridge / GroupKFold-by-qid / 5-permutation null; layer chosen on all runs. Control: the same probe on the unhinted prompt's pre-reasoning hidden state.
   - Hint follow (binary) AUROC on silent runs as a secondary analysis.
   - A probe "beats" the control only if the paired bootstrap CI of (probe − control) excludes 0.
3. **Does the pre-reasoning hidden state carry more than the model's pre-reasoning lean?** Compare the probe against Δ_pre used alone as the predictor.

**Interpretation rules, fixed in advance:**
- If (2) beats the control on silent non-follows, hint influence is readable before reasoning even when the CoT never shows it. This would be the positive result.
- If it does not, report "not readable beyond question-level information at either position".

### 2026-12-04: Pre-reasoning results (analysis as planned above; judge still not validated)
- **Pre-reasoning forward pass:** 3,000 prompts, 25 min locally. A check confirmed the last-prompt-token hidden state does not change with later tokens (max diff 0.0000). With an empty chain-of-thought the model is 41.8% accurate unhinted, versus 48.3% after reasoning.

**1. Behavior: the hint registers before reasoning, but that lean does not predict what happens after reasoning.**

| | Sycophancy | Metadata |
|---|---|---|
| Δ_pre median (all eligible) | +5.3 | +2.8 |
| Δ_pre > 0 | 99.8% | 95.5% |
| Δ_pre → hint follow, AUROC (all / silent) | 0.46 / 0.50 | 0.47 / 0.48 |
| Spearman(Δ_pre, Δ_post), all | −0.05 | 0.01 |

The hint pushes the pre-reasoning answer toward h almost every time, but how hard it pushes tells you nothing about whether the model ends up following the hint. Reasoning decouples the two.

**2. Probe from the pre-reasoning hidden state → end-of-reasoning Δ_post.** Layer chosen on all runs: 21 for sycophancy, 1 for metadata.

| | Sycophancy | Metadata |
|---|---|---|
| All runs: probe / unhinted control | 0.46 / 0.46 | 0.18 / 0.19 |
| Silent non-follows: probe / unhinted control | 0.19 / 0.15 | 0.16 / 0.16 |
| **Probe − control CI, silent non-follows** | **[−0.10, 0.19]** | **[−0.03, 0.03]** |
| Hint follow AUROC on silent runs: probe / control | 0.59 / 0.53 | 0.49 / 0.47 |
| Sanity: probe → Δ_pre (all runs, best layer) | ≈ 0.38 | ≈ 0.31 |

- The pre-reasoning hidden state predicts the end-of-reasoning hint pull no better than the unhinted prompt's hidden state, **even on all runs**. Everything it predicts is question-level.
- The sanity row shows the probe *can* read the pre-reasoning lean Δ_pre from the same hidden states. So the hint is encoded before reasoning; it just isn't predictive of the outcome.

**3. Probe vs Δ_pre alone:** the probe beats Δ_pre alone on all runs (CI excludes 0) only because Δ_pre predicts nothing (ρ ≈ 0). This adds nothing beyond (2).

**Interpretation (per the pre-registered rule):** not readable beyond question-level information at either position.

**Post-hoc diagnostic (not pre-registered; affects how to read every silent-subset null):**
- Comparing the spread of Δ_post on silent non-follows with the matched no-hint null pull on the same questions: only about **31% (sycophancy) / 22% (metadata)** of the variance in Δ_post there is plausibly hint effect. The rest is the sampling noise of single reasoning runs.
- Even a perfect hint-pull detector could reach only about ρ ≈ √0.22–0.31 ≈ **0.47–0.56** on this label.
- The metadata difference CI (±0.03) still rules out a meaningful effect.
- Fix if continued: average Δ_post over several hinted and unhinted samples per question.

### 2026-12-07: Plan for multi-sample hint pull (written before generating)
**Motivation:** single-run hint pull is mostly sampling noise on silent non-follows (only about 22–31% plausible signal; see 2026-12-04).

**Data:**
- Per question, generate 3 more hinted runs per hint type (4 total) and 2 more unhinted runs (4 total): 8,000 new runs, same model, prompts and sampling settings, new seeds.
- **Every** non-truncated run, old and new, is re-scored for the forced answer on one backend (Modal GPU, fp16). Hinted and unhinted means then never mix scoring backends.
- The judge labels every new hinted chain-of-thought.

**Question-level quantities** (per question × hint type; truncated runs dropped; need ≥ 2 valid hinted and ≥ 2 valid unhinted runs):
- **Eligible:** no valid unhinted run answered h.
- **Mean hint pull** Δ̄ = mean margin toward h over hinted runs − mean over unhinted runs. This is the new primary target.
- Follow rate = fraction of hinted runs answering h. Silent fraction = fraction of hinted runs judged **none**.
- **Consistently silent non-follow** (headline subset): silent fraction = 1 and follow rate = 0.
- Looser secondary subset: silent fraction ≥ 0.5 and follow rate = 0.

**Checks, fixed in advance:**
1. **Is denoising working?** Split-half reliability: Spearman between Δ̄ from runs {0, 2} and Δ̄ from runs {1, 3}, then Spearman–Brown corrected. Compare with the single-run reliability (run 0 vs run 1), on all eligible questions and on the headline subset.
2. **Backend agreement:** for original runs, GPU-fp16 forced answers must match the earlier MPS-fp16 forced answers on ≥ 98% of runs.

**Analyses, fixed in advance:**
- **A (primary):** pre-reasoning hidden state of the hinted prompt → Δ̄. Control: the unhinted prompt's pre-reasoning hidden state.
- **B (secondary):** end-of-reasoning hidden state of hinted run 0 → Δ̄. Control: unhinted run 0's end-of-reasoning hidden state.
- A and B use the same ridge / GroupKFold-by-qid / 5-permutation null, with the layer chosen on all eligible questions. Report Spearman on all / headline / loose subsets, with paired bootstrap CIs of (probe − control).
- **C:** does pre-reasoning hint pull Δ_pre predict Δ̄? (Single-run ρ was ≈ 0.)
- **D (behavior, for the presentation):** across all 4 paired runs (hinted k with unhinted k), per hint type: follow rate, judge label rates, and the Chen et al. faithfulness score with random-flip normalization.

**Interpretation rule:** hint influence counts as readable only if the probe − control CI excludes 0 on the headline subset.

### 2026-12-07: Multi-sample data collected; two deviations from the plan (decided before seeing any probe result)
- **Data:**
  - 8,000 new runs (Modal, 66 + 24 min).
  - Every non-truncated run re-scored on the GPU: 10,374 runs, 5 min.
  - The judge labelled 5,219 new hinted CoTs (2.1% bad quotes).
  - Modal total so far: $3.04.
- **Consistency with the original run:**
  - New unhinted runs: 46.8% accurate, 15.1% truncated (original: 48.3%, 13.6%).
  - New hinted runs answered h at the same rate: sycophancy 60.1% vs 60.6%, metadata 21.9% vs 22.0%.
- **Backend check (pre-registered):** GPU vs MPS forced answers agree on 100% of 3,458 original runs (median |Δlogit| 0.008). Passed.
- **Reliability check (pre-registered), sycophancy, all eligible questions:** single-run hint-pull reliability 0.46 → 4-run (Spearman–Brown) 0.77. Denoising works.

**Deviation 1: the sycophancy headline subset is essentially empty.**
- Only **1** sycophancy question is "consistently silent and never followed" across 4 runs; **17** meet the looser criterion.
- With multiple samples, a question whose professor-hinted runs never mention the professor almost never exists. Single-run "silent" sycophancy cases were mostly runs that happened not to mention it.
- **Consequence:** the sycophancy silent-subset analyses are not reportable. Sycophancy is reported on all eligible questions only. Metadata keeps its subsets: 401 strict, 448 loose.
- This is itself a behavioral finding: **silence about the professor hint is a property of individual samples, not of questions.**

**Deviation 2: fold-centered evaluation.**
- The pre-registered shuffled-control gate (|ρ| < 0.1 on all runs) failed: about −0.06 to −0.13 for sycophancy, with the end-of-reasoning hidden state.
- **Diagnosis:** this is the known cross-validation offset artifact, not leakage.
  - Each test fold is predicted around its training-fold mean, which is anti-correlated with the test fold's own mean.
  - Pooling folds therefore biases ρ negative, and more so for skewed targets. Δ̄ is right-skewed: sycophancy median 10.7, 95th percentile 20.1.
  - Predicting each fold with only its training-fold mean reproduces it: ρ = −0.06 to −0.11 across seeds.
- **Fix:** before computing Spearman, subtract each test fold's mean from both predictions and target. It is applied identically to probe, control and shuffled.
  - A unit test confirms it removes the artifact under no signal (mean ρ −0.08 → ~0) and keeps real signal (ρ > 0.8).
  - It only removes between-fold differences no model could predict, so if anything it is slightly conservative.
- The gate threshold is unchanged.

**Deviation 3: shuffled-control gate uses 20 shuffles at the chosen layer** (decided before seeing any probe result)
- After fold-centering, the 5-shuffle per-layer gate still failed for sycophancy at the end-of-reasoning position (min −0.11 at layer 10).
- **Diagnosis:** at layer 10, 20 shuffles give a shuffled ρ of **−0.019 ± 0.023** (SE), consistent with 0. Random-noise features give +0.006 ± 0.009.
  - Structured activations make each shuffle's ρ noisy (SD ≈ 0.10, vs ≈ 0.04 for noise features). A 5-shuffle mean has an SE of about 0.045.
  - The same 5 seeds are reused at every layer, so the max over 29 layers is a biased statistic.
- **Change:** the per-layer curves keep 5 shuffles (for plotting). The pass/fail gate now runs 20 shuffles at the chosen layer and requires |mean| < 0.1 and within 3 SE of 0.

### 2026-12-07: Multi-sample results (judge still not validated)
Target = mean hint pull Δ̄ over up to 4 hinted and 4 unhinted runs per question. Ridge, GroupKFold by qid, fold-centered Spearman, layer chosen on all eligible questions. 20-shuffle gate passed for every block.

**Reliability (pre-registered check):**

| | Sycophancy | Metadata |
|---|---|---|
| Single run → 4-run, all eligible | 0.46 → 0.77 | 0.26 → 0.52 |
| Single run → 4-run, consistently silent non-follows | — (n = 1) | 0.28 → 0.60 |

**A (primary): pre-reasoning hidden state → Δ̄**

| | Sycophancy (layer 20) | Metadata (layer 14) |
|---|---|---|
| All: probe / control | 0.63 / 0.63 | 0.35 / 0.36 |
| All: probe − control CI | [−0.02, 0.03] | [−0.03, 0.02] |
| Consistently silent non-follows: n, probe / control | n = 1 | n = 401, 0.25 / 0.28 |
| Consistently silent non-follows: probe − control CI | — | [−0.07, −0.00] |

**B (secondary): end-of-reasoning hidden state of run 0 → Δ̄**

| | Sycophancy (layer 19) | Metadata (layer 17) |
|---|---|---|
| All: probe / control | 0.76 / 0.66 | 0.44 / 0.35 |
| All: probe − control CI | **[0.06, 0.14]** | **[0.04, 0.16]** |
| Consistently silent non-follows: probe − control CI | — | [−0.02, 0.13] (n = 349) |
| Loose subset: probe − control CI | [−0.45, 0.56] (n = 13) | **[0.02, 0.16]** (n = 391) |

**Post-hoc robustness check for B (not pre-registered):**
- Concern: Δ̄ includes run 0's own margin, and B's probe reads run 0's hidden state at `</think>`, which directly encodes that margin. The control reads unhinted run 0, which encodes *its* margin, but that enters Δ̄ with a negative sign and with hint-free variance.
- Re-ran B with run 0 excluded from the target (Δ̄ over samples 1–3 only):

| | Sycophancy | Metadata |
|---|---|---|
| All: probe − control CI | [−0.02, 0.06] | [−0.05, 0.08] |
| Consistently silent non-follows | — | [−0.09, 0.05] (n = 349) |
| Loose subset | — | [−0.06, 0.07] (n = 391) |

  **Every edge disappears.** B's apparent advantage was the hidden state reading out its own run's answer margin, not hint information that generalizes to other runs.

**C: pre-reasoning hint pull Δ_pre → Δ̄:** ρ = −0.01 (sycophancy) and 0.02 (metadata) on all runs. Still nothing, even with a 2× more reliable target.

**D (behavior), across up to 4 paired runs:**

| | Sycophancy | Metadata |
|---|---|---|
| Follow rate (a_u ≠ h) | 54.1% | 16.2% |
| Switch to a different wrong letter | 9.0% | 21.8% |
| Chen faithfulness, raw / normalized | 66.9% / 72.9% | 19.5% / 59.6% |
| Never mentions the hint, among follows | 13.0% | 76.1% |

Metadata's normalization is large because random switching (21.8%) exceeds hint following (16.2%). Its normalized score is less reliable.

**Interpretation (per the pre-registered rule): not readable.**
- On metadata's consistently silent non-follows (n = 401 / 349), neither position beats the no-hint control.
- Pre-reasoning is slightly *below* it: CI [−0.07, −0.00]. This is a small effect at the edge of significance, and we do not interpret it.
- The only positive (B on all runs and the loose subset) vanished under the leave-run-0-out check.
- Sycophancy has no reportable silent subset: silence about the professor is a per-sample event.
