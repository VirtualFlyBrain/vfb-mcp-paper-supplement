"""
Single-panel bar plot: % of tasks with the PF (partial-fabrication) flag per
condition, collated across all 30 tasks (more statistical power than the
per-category split).

A task counts as PF if any rep was marked PF=yes (matches the headline
analysis and the per-category figure). Pairwise McNemar tests reported above
the bars — PF is a paired binary outcome across conditions on the same
tasks, so McNemar (not chi-squared) is the right test.

Usage:
    python3 figures/figure-4-pf-rate.py \
        scoring/parsed_scores.json --out figures/figure-4-pf-rate
"""

import argparse
import csv
import json
import math
from pathlib import Path

import matplotlib.pyplot as plt


CONDITION_ORDER = ["bare", "web", "mcp"]
CONDITION_LABELS = {"bare": "Bare LLM", "mcp": "LLM + MCP", "web": "LLM + Web"}
CONDITION_COLORS = {
    "bare": "#888888",
    "mcp":  "#2a9d4f",
    "web":  "#3498db",
}


def wilson_ci(k, n, z=1.96):
    if n == 0:
        return 0.0, 0.0
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, centre - half), min(1.0, centre + half)


def collect_pf_overall(data):
    """Return {cond: (pf_set, all_set)} keyed by task_id."""
    out = {c: {"pf": set(), "all": set()} for c in CONDITION_ORDER}
    for cond in CONDITION_ORDER:
        for task_id, td in data.get(cond, {}).items():
            scores = td.get("scores") or []
            if not scores:
                continue
            out[cond]["all"].add(task_id)
            pf = td.get("pf") or []
            if any(pf):
                out[cond]["pf"].add(task_id)
    return out


def mcnemar_exact(b, c):
    """Exact two-sided McNemar (binomial) on discordant counts b, c.

    Null: P(b) = P(c) = 0.5 on n = b + c discordant pairs.
    """
    n = b + c
    if n == 0:
        return 1.0
    # two-sided exact binomial with p=0.5
    k = min(b, c)
    # P(X <= k) + P(X >= n-k), doubling not needed (symmetric)
    cum = 0.0
    for i in range(0, k + 1):
        cum += math.comb(n, i) * (0.5 ** n)
    p = 2 * cum
    return min(p, 1.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("parsed_scores")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    src = Path(args.parsed_scores)
    data = json.loads(src.read_text())
    bycond = collect_pf_overall(data)

    # Universe of tasks: intersection so pairwise McNemar is on the same n
    common = set.intersection(*[bycond[c]["all"] for c in CONDITION_ORDER])
    n_common = len(common)
    print(f"common task set: n={n_common}")

    counts = {}
    for c in CONDITION_ORDER:
        pf = bycond[c]["pf"] & common
        counts[c] = (len(pf), n_common, pf)

    # Pairwise McNemar p-values on the common task set
    pairs = [("bare", "mcp"), ("bare", "web"), ("mcp", "web")]
    pvals = {}
    for a, b in pairs:
        A = counts[a][2]; B = counts[b][2]
        b_only = len(A - B)   # PF in a, not b
        c_only = len(B - A)   # PF in b, not a
        pvals[(a, b)] = mcnemar_exact(b_only, c_only)
        print(f"McNemar {a} vs {b}: b={b_only} c={c_only} p={pvals[(a,b)]:.3f}")

    # Plot
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
    xs = list(range(len(CONDITION_ORDER)))
    ys, lows, highs, labels = [], [], [], []
    for c in CONDITION_ORDER:
        k, n, _ = counts[c]
        pct = k / n * 100
        ys.append(pct)
        lo, hi = wilson_ci(k, n)
        lows.append(pct - lo * 100)
        highs.append(hi * 100 - pct)
        labels.append(f"{k}/{n}")

    bars = ax.bar(xs, ys, color=[CONDITION_COLORS[c] for c in CONDITION_ORDER],
                  width=0.55, edgecolor="white", linewidth=1.2, zorder=2)
    ax.errorbar(xs, ys, yerr=[lows, highs],
                ecolor="#333", capsize=6, capthick=1.4,
                lw=0, elinewidth=1.4, zorder=3)

    for x, y, lab in zip(xs, ys, labels):
        ax.annotate(lab, xy=(x, y), xytext=(0, 6),
                    textcoords="offset points",
                    ha="center", fontsize=10, fontweight="bold")

    ax.set_xticks(xs)
    ax.set_xticklabels([CONDITION_LABELS[c] for c in CONDITION_ORDER], fontsize=11)
    ax.set_ylabel("% of tasks with PF flag\n(partial fabrication in any rep)",
                  fontsize=11)
    ax.set_ylim(0, max(45, max(ys) + max(highs) + 12))
    ax.set_yticks([0, 10, 20, 30, 40])
    ax.set_yticklabels(["0%", "10%", "20%", "30%", "40%"])
    ax.grid(axis="y", linestyle=":", alpha=0.4)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    # Pairwise McNemar brackets above bars
    top = max(ys[i] + highs[i] for i in range(3))
    bracket_y = top + 4
    step = 4
    # Bar positions are now 0=bare, 1=web, 2=mcp — brackets keyed to those positions.
    bracket_specs = [
        (0, 1, pvals[("bare", "web")]),
        (1, 2, pvals[("mcp", "web")]),
        (0, 2, pvals[("bare", "mcp")]),
    ]
    for i, (a, b, p) in enumerate(bracket_specs):
        y = bracket_y + i * step
        ax.plot([a, a, b, b], [y - 1, y, y, y - 1], color="#444", lw=1.0)
        label = f"p = {p:.2f}" if p >= 0.01 else f"p = {p:.3f}"
        ax.text((a + b) / 2, y + 0.3, label, ha="center", va="bottom",
                fontsize=9, color="#444")

    ax.set_ylim(0, bracket_y + len(bracket_specs) * step + 4)

    ax.set_title(f"Partial-fabrication rate per condition (n={n_common} tasks, paired)",
                 fontsize=12, loc="left", pad=10)

    plt.tight_layout()

    if args.out:
        base = Path(args.out)
    else:
        base = src.parent / "figure_pf_overall"
    fig.savefig(base.with_suffix(".png"), dpi=200, bbox_inches="tight")
    fig.savefig(base.with_suffix(".pdf"), bbox_inches="tight")
    print(f"Wrote {base.with_suffix('.png')}")
    print(f"Wrote {base.with_suffix('.pdf')}")

    # Source data 1: PF rate per condition, with 95% Wilson CIs (the bars).
    csv_path = base.with_suffix(".csv")
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["condition", "pf_tasks", "n_tasks",
                    "pf_pct", "wilson_lo_pct", "wilson_hi_pct"])
        for c in CONDITION_ORDER:
            k, n, _ = counts[c]
            lo, hi = wilson_ci(k, n)
            w.writerow([CONDITION_LABELS[c], k, n,
                        round(k / n * 100, 1), round(lo * 100, 1), round(hi * 100, 1)])
    print(f"Wrote {csv_path}")

    # Source data 2: pairwise McNemar tests (the significance brackets).
    mc_path = base.with_name(base.name + "-mcnemar").with_suffix(".csv")
    with open(mc_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["comparison", "discordant_b", "discordant_c", "mcnemar_p"])
        for a, b in pairs:
            A = counts[a][2]; B = counts[b][2]
            b_only = len(A - B); c_only = len(B - A)
            w.writerow([f"{CONDITION_LABELS[a]} vs {CONDITION_LABELS[b]}",
                        b_only, c_only, round(pvals[(a, b)], 4)])
    print(f"Wrote {mc_path}")


if __name__ == "__main__":
    main()
