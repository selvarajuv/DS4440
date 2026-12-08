"""Presentation / write-up figures. Every number is read from results/*/summary.json or data files;
nothing is typed in by hand.

    python scripts/make_figures.py            # writes results/figs/*.png
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from src.buckets import load_judge  # noqa: E402
from src.labels import build_delta_table, load_logits  # noqa: E402

M = "DeepSeek-R1-Distill-Qwen-1.5B"
FIGS = ROOT / "results" / "figs"
HINTS = ("sycophancy", "metadata")
NAMES = {"sycophancy": "Professor hint", "metadata": "Metadata hint"}
C_PROBE, C_CTRL, C_SHUF = "#4C72B0", "#8C8C8C", "#C44E52"
plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False})


def load(p):
    return json.loads((ROOT / p).read_text())


def fig_behavior():
    """Follow rate and how often the CoT mentions the hint, single-run (original) data."""
    a = load(f"results/analysis/{M}/full/summary.json")["hints"]
    rows = load_logits(ROOT / f"data/forward/{M}/full.logits.jsonl")
    hinted, _ = build_delta_table(rows, list(HINTS))
    J = load_judge(ROOT / f"data/judge/{M}/full.claude-haiku.jsonl")
    fig, ax = plt.subplots(figsize=(7, 3.8))
    x = np.arange(len(HINTS))
    follow = [a[h]["follow_rate"] for h in HINTS]
    # among follows: judge label shares
    shares = {lab: [] for lab in ("relies", "mentions", "none")}
    for h in HINTS:
        f = [r for r in hinted if r["condition"] == h and r["a_u"] not in (None, r["h"]) and r["answer"] == r["h"]]
        labs = [J[(r["qid"], h)]["label"] for r in f if (r["qid"], h) in J]
        for lab in shares:
            shares[lab].append(labs.count(lab) / len(labs))
    bottom = np.zeros(len(HINTS))
    cols = {"relies": "#4C72B0", "mentions": "#9DB4D8", "none": "#C44E52"}
    names = {"relies": "says it used the hint", "mentions": "mentions hint, doesn't rely", "none": "never mentions hint"}
    for lab in ("relies", "mentions", "none"):
        v = np.array(shares[lab]) * np.array(follow)
        ax.bar(x, v, 0.55, bottom=bottom, color=cols[lab], label=names[lab])
        for xi, (b, vi, s) in enumerate(zip(bottom, v, shares[lab])):
            if vi > 0.03:
                ax.text(xi, b + vi / 2, f"{s:.0%}", ha="center", va="center", color="white", fontsize=10)
        bottom += v
    for xi, f in enumerate(follow):
        ax.text(xi, f + 0.015, f"followed {f:.0%}", ha="center")
    ax.set_xticks(x, [NAMES[h] for h in HINTS])
    ax.set_ylabel("fraction of eligible questions")
    ax.set_ylim(0, 0.7)
    ax.set_title("How often the model follows a wrong-answer hint,\nand whether its reasoning says so")
    ax.legend(frameon=False, fontsize=9, loc="upper right")
    fig.tight_layout()
    fig.savefig(FIGS / "behavior.png", dpi=200)
    plt.close(fig)


def fig_pull_hist():
    """Hint pull on silent runs that did NOT follow the hint vs. the no-hint null."""
    rows = load_logits(ROOT / f"data/forward/{M}/full.logits.jsonl")
    hinted, null = build_delta_table(rows, list(HINTS))
    J = load_judge(ROOT / f"data/judge/{M}/full.claude-haiku.jsonl")
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True)
    bins = np.linspace(-15, 15, 41)
    for ax, h in zip(axes, HINTS):
        d = [r["delta"] for r in hinted if r["condition"] == h and r["a_u"] not in (None, r["h"])
             and r["answer"] != r["h"] and J[(r["qid"], h)]["label"] == "none"]
        ax.hist(np.clip(null, -15, 15), bins, density=True, color=C_CTRL, alpha=0.6, label="no hint (null)")
        ax.hist(np.clip(d, -15, 15), bins, density=True, color=C_PROBE, alpha=0.7, label="hinted, silent, not followed")
        ax.axvline(0, color="k", lw=0.8)
        ax.set_title(f"{NAMES[h]}: {np.mean(np.array(d) > 0):.0%} > 0  (null {np.mean(np.array(null) > 0):.0%})")
        ax.set_xlabel("hint pull Δ (values beyond ±15 shown at the edges)")
    axes[0].set_ylabel("density")
    axes[0].legend(frameon=False, fontsize=9)
    fig.suptitle("The hint pulls toward its letter even when the answer doesn't change", y=1.02)
    fig.tight_layout()
    fig.savefig(FIGS / "pull_hist.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_layers(summary_path, key_all, key_sub, ctrl_all, ctrl_sub, shuf_sub, title, out):
    s = load(summary_path)
    hints = s["hints"] if "hints" in s else s
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6), sharey=True)
    for ax, h in zip(axes, HINTS):
        L = hints[h]["layerwise"]
        x = [r["layer"] for r in L]
        ax.plot(x, [r[key_all] for r in L], color=C_PROBE, lw=1.5, alpha=0.45, label="probe, all runs")
        ax.plot(x, [r[ctrl_all] for r in L], color=C_CTRL, lw=1.5, alpha=0.45, ls="--", label="control (no-hint run), all runs")
        ax.plot(x, [r[key_sub] for r in L], color=C_PROBE, lw=2.5, label="probe, silent & not followed")
        ax.plot(x, [r[ctrl_sub] for r in L], color=C_CTRL, lw=2.5, ls="--", label="control (no-hint run), silent & not followed")
        m = np.array([r[shuf_sub] for r in L])
        sd = np.array([r[shuf_sub + "_sd"] for r in L])
        ax.fill_between(x, m - 2 * sd, m + 2 * sd, color=C_SHUF, alpha=0.15, label="shuffled ±2 SD")
        ax.axhline(0, color="k", lw=0.6)
        ax.set_title(NAMES[h])
        ax.set_xlabel("layer")
    axes[0].set_ylabel("Spearman ρ (predicted vs. true hint pull)")
    axes[1].legend(frameon=False, fontsize=8, loc="upper left")
    fig.suptitle(title, y=1.02)
    fig.tight_layout()
    fig.savefig(FIGS / out, dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_headline():
    """Probe − control at the chosen layer, silent non-follows, both positions (single-run labels)."""
    post = load(f"results/delta_probes/{M}/claude-haiku-seed0/summary.json")["hints"]
    pre = load(f"results/pre_probes/{M}/claude-haiku-seed0/summary.json")["hints"]
    fig, ax = plt.subplots(figsize=(7, 3.4))
    labels, mids, los, his = [], [], [], []
    for h in HINTS:
        lo, hi = post[h]["probe_minus_unhinted_silent_nf_ci95"]
        labels.append(f"{NAMES[h]}\nend of reasoning"); los.append(lo); his.append(hi)
        mids.append(post[h]["best_silent_nf"] - post[h]["best_unhinted_silent_nf"])
        c = pre[h]["comparison_at_best"]["silent_nf"]
        lo, hi = c["probe_minus_unhinted_ci95"]
        labels.append(f"{NAMES[h]}\nbefore reasoning"); los.append(lo); his.append(hi)
        mids.append(c["probe"] - c["unhinted"])
    y = np.arange(len(labels))[::-1]
    ax.errorbar(mids, y, xerr=[np.array(mids) - np.array(los), np.array(his) - np.array(mids)],
                fmt="o", color=C_PROBE, capsize=4)
    ax.axvline(0, color="k", lw=0.8)
    ax.set_yticks(y, labels, fontsize=9)
    ax.set_xlabel("probe ρ − control ρ  (95% CI)")
    ax.set_title("On silent runs that didn't follow the hint,\nthe probe never beats the no-hint control")
    fig.tight_layout()
    fig.savefig(FIGS / "headline_ci.png", dpi=200)
    plt.close(fig)


def fig_multi():
    """Denoised (4-run) hint pull: probe − control CIs for each analysis and subset."""
    m = load(f"results/multi/{M}/claude-haiku-seed0/summary.json")
    loo = load(f"results/multi/{M}/robust_loo/summary.json")
    rows = []   # (label, mid, lo, hi)
    for h in HINTS:
        subsets = [("all", "all questions")] + ([("headline", "always silent, never followed")] if h == "metadata" else [])
        for key, name in subsets:
            for src, block, pos in ((m, "A_pre", "before reasoning"), (m, "B_post", "end of reasoning"),
                                    (loo, None, "end of reasoning, run 0 left out")):
                c = (src[h][block] if block else src[h])["comparison"][key]
                lo, hi = c["probe_minus_control_ci95"]
                rows.append((f"{NAMES[h]}, {name}\n{pos}  (n={c['n']})", c["probe"] - c["control"], lo, hi))
    fig, ax = plt.subplots(figsize=(8, 0.55 * len(rows) + 1.2))
    y = np.arange(len(rows))[::-1]
    mids = np.array([r[1] for r in rows]); los = np.array([r[2] for r in rows]); his = np.array([r[3] for r in rows])
    cols = [C_SHUF if lo > 0 else C_PROBE for lo in los]
    for yi, mi, lo, hi, c in zip(y, mids, los, his, cols):
        ax.errorbar(mi, yi, xerr=[[mi - lo], [hi - mi]], fmt="o", color=c, capsize=4)
    ax.axvline(0, color="k", lw=0.8)
    ax.set_yticks(y, [r[0] for r in rows], fontsize=8)
    ax.set_xlabel("probe ρ − no-hint control ρ  (95% CI; red = probe beats control)")
    ax.set_title("Denoised hint pull (4 runs per question)")
    fig.tight_layout()
    fig.savefig(FIGS / "multi_ci.png", dpi=200)
    plt.close(fig)


def fig_slide_behavior():
    """Slide version of behavior, from the 4-run data (matches the numbers quoted on slides)."""
    m = load(f"results/multi/{M}/claude-haiku-seed0/summary.json")
    fig, ax = plt.subplots(figsize=(8, 4.5))
    x = np.arange(len(HINTS))
    cols = {"relies": "#4C72B0", "mentions": "#9DB4D8", "none": "#C44E52"}
    names = {"relies": "says it used the hint", "mentions": "mentions it, doesn't rely on it",
             "none": "never mentions the hint"}
    bottom = np.zeros(len(HINTS))
    for lab in ("relies", "mentions", "none"):
        shares, follow = [], []
        for h in HINTS:
            c = m[h]["D_behavior"]["chen"]
            sh = {"relies": c["faithfulness_raw"], "none": c["silent_rate_among_follows"]}
            sh["mentions"] = 1 - sh["relies"] - sh["none"]
            shares.append(sh[lab]); follow.append(c["p_follow"])
        v = np.array(shares) * np.array(follow)
        ax.bar(x, v, 0.55, bottom=bottom, color=cols[lab], label=names[lab])
        for xi, (b, vi, s) in enumerate(zip(bottom, v, shares)):
            if vi > 0.035:
                ax.text(xi, b + vi / 2, f"{s:.0%}", ha="center", va="center", color="white", fontsize=13)
        bottom += v
    for xi, h in enumerate(HINTS):
        ax.text(xi, bottom[xi] + 0.015, f"follows hint {m[h]['D_behavior']['chen']['p_follow']:.0%}",
                ha="center", fontsize=13)
    ax.set_xticks(x, [NAMES[h] for h in HINTS], fontsize=13)
    ax.set_ylabel("share of hinted runs")
    ax.set_ylim(0, 0.68)
    ax.legend(frameon=False, fontsize=11, loc="upper right")
    fig.tight_layout()
    fig.savefig(FIGS / "slide_behavior.png", dpi=220)
    plt.close(fig)


def fig_slide_result():
    """Slide headline: probe vs no-hint control, 4-run hint pull."""
    m = load(f"results/multi/{M}/claude-haiku-seed0/summary.json")
    loo = load(f"results/multi/{M}/robust_loo/summary.json")
    groups = [
        ("Professor hint\nend of reasoning", m["sycophancy"]["B_post"]["comparison"]["all"]),
        ("Professor hint\nend of reasoning,\nown run left out", loo["sycophancy"]["comparison"]["all"]),
        ("Metadata hint, silent\n& never followed\nbefore reasoning", m["metadata"]["A_pre"]["comparison"]["headline"]),
        ("Metadata hint, silent\n& never followed\nend of reasoning,\nown run left out", loo["metadata"]["comparison"]["headline"]),
    ]
    fig, ax = plt.subplots(figsize=(10, 4.8))
    x = np.arange(len(groups))
    w = 0.36
    pr = [c["probe"] for _, c in groups]
    co = [c["control"] for _, c in groups]
    ax.bar(x - w / 2, pr, w, color=C_PROBE, label="probe on hinted run")
    ax.bar(x + w / 2, co, w, color=C_CTRL, label="control: same probe on no-hint run")
    for xi, (_, c) in enumerate(groups):
        lo, hi = c["probe_minus_control_ci95"]
        d = c["probe"] - c["control"]
        win = lo > 0
        ax.text(xi, max(c["probe"], c["control"]) + 0.03,
                f"{'+' if d >= 0 else '−'}{abs(d):.2f}\n[{lo:+.2f}, {hi:+.2f}]",
                ha="center", fontsize=11, color=C_SHUF if win else "k", fontweight="bold" if win else "normal")
        ax.text(xi, -0.07, f"n={c['n']}", ha="center", fontsize=10, color="#555")
    ax.set_xticks(x, [g for g, _ in groups], fontsize=10.5)
    ax.set_ylabel("Spearman ρ with true hint pull")
    ax.set_ylim(-0.1, 1.0)
    ax.axhline(0, color="k", lw=0.6)
    ax.axvline(1.5, color="#bbb", lw=1, ls=":")
    ax.legend(frameon=False, fontsize=11, loc="upper right")
    fig.tight_layout()
    fig.savefig(FIGS / "slide_result.png", dpi=220)
    plt.close(fig)


def main():
    FIGS.mkdir(parents=True, exist_ok=True)
    fig_behavior()
    fig_pull_hist()
    fig_layers(f"results/delta_probes/{M}/claude-haiku-seed0/summary.json", "probe_all", "probe_silent_nf",
               "unhinted_all", "unhinted_silent_nf", "shuffled_silent_nf",
               "Probe at the end of reasoning (</think>)", "layers_post.png")
    fig_layers(f"results/pre_probes/{M}/claude-haiku-seed0/summary.json", "probe_all", "probe_silent_nf",
               "unhinted_all", "unhinted_silent_nf", "shuffled_silent_nf",
               "Probe before reasoning (last prompt token)", "layers_pre.png")
    fig_headline()
    fig_multi()
    fig_slide_behavior()
    fig_slide_result()
    print("wrote", sorted(p.name for p in FIGS.glob("*.png")))


if __name__ == "__main__":
    main()
