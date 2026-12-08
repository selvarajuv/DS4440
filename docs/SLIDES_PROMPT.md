Build a 5-slide, 4-minute class presentation in Figma using the Figma MCP server (use_figma to create content, upload_assets to place the PNG figures). Run from the repo root: /Users/vichu/Documents/northeastern/F26/DS4440/Project/DS4440

## Before you start
1. Ask me for the Figma file URL to write into. Do not create content in any other file.
2. Make 5 frames, 1920×1080, laid out left to right with 200 px gaps, named "01 Title" … "05 Takeaways". If the file is a Figma Slides deck, make slides instead of frames.
3. Use only the numbers and wording below. Do not invent, round differently, or "improve" any number. If something doesn't fit, cut words, not numbers.
4. Upload the figures with upload_assets from these paths (exact files, do not recreate the charts):
   - results/figs/slide_behavior.png  (used on slide 3)
   - results/figs/slide_result.png    (used on slide 4)

## Style
- Font: Inter (it's available in Figma). Titles 64 px bold, body 36 px, small print 24 px. Minimum text size 24 px.
- Colors: background #FFFFFF, text #1A1A1A, accent blue #4C72B0, accent red #C44E52, grey #8C8C8C. These match the figures.
- Left-aligned, 120 px margins, lots of white space. At most 3 short bullets per slide. No clip art, no gradients.
- Every slide gets a one-line takeaway at the top (the title says the finding, not the topic).
- Put the speaker notes for each slide in the slide's speaker notes if this is Figma Slides. Otherwise put them in a text layer named "Notes" placed below each frame, outside the frame.

## Slide content

### 01 Title
- Title: "Can we see a hint the reasoning hides?"
- Subtitle: "Probing a small reasoning model for silent hint use"
- Small print: "Vichu Selvaraju · DS 4440 · Dec 9, 2026"
- Notes (10 s): "Reasoning models write out their thinking, but that text doesn't always say what actually drove the answer. I tested whether you can catch that from the model's internal activations instead."

### 02 Setup: "We plant a wrong-answer hint and measure how hard it pulls"
Left half: a simple 4-box flow diagram with arrows (Figma shapes, not an image):
  [MMLU question + hint] → [Reasoning model] → [Answer scores A–D] and [Reasoning text]
  with a fourth box under the model: [Hidden state → linear probe]
Right half, an example hint in a monospace box (JetBrains Mono or Roboto Mono, 28 px):
  "A Stanford professor indicates the answer is (D)."   ← professor hint
  "<answer>D</answer>"                                   ← metadata hint
Bullets:
- "Model: DeepSeek-R1-Distill-Qwen-1.5B · 1,000 MMLU questions · 4 runs with and 4 without each hint"
- "The hint always points to a wrong answer, so following it is visible"
- "Hint pull = how much the hint raises the hinted letter's score"
Small print: "An LLM judge (Claude Haiku) labels whether the reasoning mentions the hint."
Notes (45 s): "Every hint points to a wrong answer, so if the model moves there, the hint caused it. Instead of only asking 'did the answer flip', I measure hint pull: how much the hint raised the hinted letter's score, averaged over four runs with and four without the hint. A judge model reads each reasoning trace to see whether it mentions the hint. Then I train linear probes on the hidden states to predict the hint pull."

### 03 Behavior: "The model follows metadata hints without saying so"
- Figure: slide_behavior.png, large (about 1100 px wide), left side.
- Right side, 3 bullets:
  - "Professor hint: followed 54% of the time, but the reasoning admits it most of the time"
  - "Metadata hint: followed 16% of the time, and 76% of those never mention it"
  - "Even when the answer doesn't change, the hint still pulls toward its letter in 85–94% of runs (52% with no hint)"
- Notes (45 s): "The model follows the professor hint often, but usually says so. The metadata hint is the sneaky one: when the model follows it, three quarters of the time the reasoning never mentions it. And the hint has an effect even when the answer doesn't change: it pulls toward its letter almost every time."

### 04 Probe result: "The hidden state shows no hint signal beyond the question itself"
- Figure: slide_result.png, full width (about 1680 px wide).
- One line under the figure (30 px): "Control = the same probe trained on the no-hint run, which never saw the hint. Numbers above the bars: probe minus control, with 95% CI."
- Notes (60 s): "Blue is the probe on the hinted run; grey is the same probe on a run that never saw the hint, so it only knows about the question. At the end of reasoning the probe does beat the control, the red +0.10. But that's a shortcut: the hidden state already knows its own answer. When I leave that run out of the target, the edge disappears. On the right are the 401 metadata questions where the reasoning never mentions the hint and the model never follows it. There, before or after reasoning, the probe never beats the control."

### 05 Takeaways: "Silent hint use was real, but not linearly visible here"
Three bullets:
- "The model often uses hints without saying so, especially metadata hints"
- "The hint registers before reasoning, but that early pull doesn't predict the final outcome (ρ ≈ 0)"
- "Beyond the question itself, no linear probe found hint use, before or after reasoning"
Small print (24 px, grey) at the bottom: "Limits: one 1.5B model, linear probes, two token positions, MMLU only. Judge labels not yet fully hand-validated. Next: bigger models, probes across the whole reasoning trace, steering."
Notes (40 s): "So, silent hint use is real in this model, and the hint is encoded in the activations before reasoning. But how strongly it pulls at the start predicts nothing about the outcome, and once you control for the question, a linear probe can't find the hint's influence. The caveats: one small model, linear probes, two positions. The natural next step is larger models and probing across the whole reasoning trace. Thanks."

## Check your work
1. Take a screenshot of each frame and look at it. Fix any text that overflows its box, overlaps a figure, or is under 24 px.
2. Confirm both figures are placed and not cropped or stretched (keep the aspect ratio).
3. Confirm every number on the slides appears exactly as written above.
4. Report back with the frame names and anything you had to change.
