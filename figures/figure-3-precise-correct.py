"""
Single-panel line plot: % of tasks scoring "precisely correct" (2) per category,
plotted as one line per condition (Bare / MCP / Web).

The headline visual for the benchmark: "how often does each system give a
verifiably-precise answer at each category of question complexity?"

Usage:
    python3 figures/figure-3-precise-correct.py \
        scoring/parsed_scores.json --out figures/figure-3-precise-correct
"""

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt


CONDITION_ORDER = ["bare", "web", "mcp"]
# Category IDs are numbered by empirical difficulty for non-MCP systems:
# 1=simple knowledge, 2=integrative/survey, 3=multi-hop,
# 4=graph traversal / quantitative.
CATEGORY_ORDER = [1, 2, 3, 4]
CATEGORY_LABELS = {
    1: "Category 1\nSimple knowledge",
    2: "Category 2\nIntegrative / survey",
    3: "Category 3\nMulti-hop",
    4: "Category 4\nGraph traversal /\nquantitative",
}
CONDITION_LABELS = {"bare": "Bare LLM", "mcp": "LLM + MCP", "web": "LLM + Web"}
CONDITION_COLORS = {
    "bare": "#888888",   # neutral grey — the baseline
    "mcp":  "#2a9d4f",   # green — matches the "precisely correct" colour in the distribution plot
    "web":  "#3498db",   # blue
}
CONDITION_MARKERS = {"bare": "o", "mcp": "s", "web": "^"}


def median(lst):
    if not lst:
        return None
    s = sorted(lst)
    n = len(s)
    if n % 2:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2]) / 2


def get_category(task_id):
    return int(task_id.split(".")[0].lstrip("T"))


def wilson_ci(k, n, z=1.96):
    """Wilson score 95% confidence interval for a proportion."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, centre - half), min(1.0, centre + half)


def collect_pct_precise(data):
    """Return per_category_pct[category][condition] = (k, n) where k = #tasks with median=2."""
    out = defaultdict(lambda: {c: [0, 0] for c in CONDITION_ORDER})
    for cond in CONDITION_ORDER:
        for task_id, td in data.get(cond, {}).items():
            scores = td.get("scores") or []
            if not scores:
                continue
            category = get_category(task_id)
            med = median(scores)
            out[category][cond][1] += 1                # n
            if round(med) == 2:
                out[category][cond][0] += 1            # k
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("parsed_scores", help="Path to parsed_scores.json")
    p.add_argument("--out", default=None,
                   help="Output path without extension. Defaults to a sibling of parsed_scores.")
    p.add_argument("--no-ci", action="store_true",
                   help="Suppress 95% Wilson confidence intervals (cleaner for slides).")
    args = p.parse_args()

    src = Path(args.parsed_scores)
    data = json.loads(src.read_text())
    per_category = collect_pct_precise(data)
    # Use CATEGORY_ORDER for x-axis arrangement, filter to categories present in data.
    categories = [t for t in CATEGORY_ORDER if t in per_category]
    # x positions are 1..N regardless of original category number
    x_pos_for = {t: i + 1 for i, t in enumerate(categories)}

    fig, ax = plt.subplots(figsize=(8, 4.8))

    for cond in CONDITION_ORDER:
        xs = []
        ys = []
        lows = []
        highs = []
        labels = []
        for category in categories:
            k, n = per_category[category][cond]
            if n == 0:
                continue
            xs.append(x_pos_for[category])
            pct = k / n * 100
            ys.append(pct)
            lo, hi = wilson_ci(k, n)
            lows.append(pct - lo * 100)
            highs.append(hi * 100 - pct)
            labels.append(f"{k}/{n}")
        if not args.no_ci:
            ax.errorbar(xs, ys, yerr=[lows, highs],
                        color=CONDITION_COLORS[cond],
                        ecolor=CONDITION_COLORS[cond],
                        alpha=0.95, capsize=4, capthick=1.2, lw=0,
                        elinewidth=1.2)
        ax.plot(xs, ys,
                color=CONDITION_COLORS[cond],
                marker=CONDITION_MARKERS[cond],
                markersize=9, lw=2,
                label=CONDITION_LABELS[cond],
                zorder=3)
        # k/n annotations dropped — percentage is on the y-axis and per-category
        # n is in the x-tick labels, so the floatover counts were redundant
        # and the only source of overlap.

    # Pre-specified post-hoc significance bracket: MCP vs Web on Category 4
    # (Wilcoxon W=5.0, p=0.039; see Methods). Linking only the two markers
    # tested so the reader can see which comparison the asterisk refers to.
    # NOTE: the asterisk is fixed to the published pre-specified result computed
    # in analyse_results.py; it is NOT recomputed here, so on a re-run with
    # different data it should be re-derived from that script's output.
    if 4 in per_category and "mcp" in CONDITION_ORDER and "web" in CONDITION_ORDER:
        k_mcp, n_mcp = per_category[4]["mcp"]
        k_web, n_web = per_category[4]["web"]
        if n_mcp > 0 and n_web > 0:
            cat4_x = x_pos_for[4]
            mcp_y = k_mcp / n_mcp * 100
            web_y = k_web / n_web * 100
            bx = cat4_x + 0.22
            tx = 0.05
            ax.plot([bx - tx, bx, bx, bx - tx],
                    [mcp_y, mcp_y, web_y, web_y],
                    color="#333", lw=1.0, zorder=4, clip_on=False)
            ax.text(bx + 0.04, (mcp_y + web_y) / 2, "*",
                    ha="left", va="center", fontsize=16,
                    fontweight="bold", color="#333", clip_on=False)

    # Build x-tick labels with per-category N appended
    # N for a category = max n across conditions in that category
    tick_labels = []
    for category in categories:
        n_category = max(per_category[category][c][1] for c in CONDITION_ORDER)
        base = CATEGORY_LABELS.get(category, f"Category {category}")
        tick_labels.append(f"{base}\n(n={n_category})")
    ax.set_xticks([x_pos_for[t] for t in categories])
    ax.set_xticklabels(tick_labels, fontsize=9.5)
    ax.set_xlabel("Question category", fontsize=10.5, labelpad=10)
    ax.set_ylabel("% of tasks scoring\n'precisely correct' (score = 2)", fontsize=11)
    ax.set_ylim(-5, 115)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
    ax.grid(axis="y", linestyle=":", alpha=0.4)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax.legend(loc="center left", bbox_to_anchor=(1.02, 0.5),
              frameon=False, fontsize=10)

    plt.tight_layout()
    plt.subplots_adjust(right=0.80)

    if args.out:
        base = Path(args.out)
    else:
        base = src.parent / "figure_pct_precise"
    fig.savefig(base.with_suffix(".png"), dpi=200, bbox_inches="tight")
    fig.savefig(base.with_suffix(".pdf"), bbox_inches="tight")
    print(f"Wrote {base.with_suffix('.png')}")
    print(f"Wrote {base.with_suffix('.pdf')}")

    # Source data: precise-correct (score = 2) rate per category × condition,
    # with 95% Wilson CIs — the points and error bars plotted above.
    csv_path = base.with_suffix(".csv")
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["category", "condition", "precise_k", "n",
                    "precise_pct", "wilson_lo_pct", "wilson_hi_pct"])
        for cat in categories:
            for cond in CONDITION_ORDER:
                k, n = per_category[cat][cond]
                if n == 0:
                    continue
                lo, hi = wilson_ci(k, n)
                w.writerow([cat, CONDITION_LABELS[cond], k, n,
                            round(k / n * 100, 1), round(lo * 100, 1), round(hi * 100, 1)])
    print(f"Wrote {csv_path}")


if __name__ == "__main__":
    main()
