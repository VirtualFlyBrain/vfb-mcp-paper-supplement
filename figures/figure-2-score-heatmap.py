"""
Heatmap of score per task × condition.

Rows: 30 tasks ordered by category (T1.1 → T4.9).
Columns: Bare LLM, LLM + Web, LLM + MCP.
Cell colour encodes the median score across reps on an ordinal palette
(0 vermillion, 1 yellow, 2 bluish-green; the -1/fabricated colour is defined
but unused, as no answer scored -1).

Usage:
    python3 figures/figure-2-score-heatmap.py \
        scoring/parsed_scores.json --out figures/figure-2-score-heatmap
"""

import argparse
import csv
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import BoundaryNorm, ListedColormap


CONDITION_ORDER = ["bare", "web", "mcp"]
CONDITION_LABELS = {"bare": "Bare LLM", "mcp": "LLM + MCP", "web": "LLM + Web"}

SCORE_ORDER = [-1, 0, 1, 2]
SCORE_LABELS = {
    -1: "−1: Fabricated",
    0:  "0: Incorrect",
    1:  "1: Generally correct",
    2:  "2: Precisely correct",
}
SCORE_COLORS = {
    -1: "#4d004b",  # dark purple — not in current data; kept for safety
    0:  "#d55e00",  # vermillion (Okabe-Ito)
    1:  "#f0e442",  # yellow (Okabe-Ito)
    2:  "#009e73",  # bluish-green (Okabe-Ito)
}


def median(lst):
    if not lst:
        return None
    s = sorted(lst)
    n = len(s)
    if n % 2:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2]) / 2


def task_sort_key(task_id):
    category, idx = task_id.lstrip("T").split(".")
    return (int(category), int(idx))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("parsed_scores")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    src = Path(args.parsed_scores)
    data = json.loads(src.read_text())

    # Collect all task IDs that appear in any condition, sorted
    task_ids = set()
    for cond in CONDITION_ORDER:
        task_ids.update(data.get(cond, {}).keys())
    task_ids = sorted(task_ids, key=task_sort_key)

    # Build the matrix [n_tasks × n_conds] of median scores
    n_tasks = len(task_ids)
    n_conds = len(CONDITION_ORDER)
    mat = np.full((n_tasks, n_conds), np.nan)
    for i, tid in enumerate(task_ids):
        for j, cond in enumerate(CONDITION_ORDER):
            scores = data.get(cond, {}).get(tid, {}).get("scores") or []
            if scores:
                m = median(scores)
                mat[i, j] = int(round(m))

    # Ordinal colormap
    cmap = ListedColormap([SCORE_COLORS[s] for s in SCORE_ORDER])
    boundaries = [-1.5, -0.5, 0.5, 1.5, 2.5]
    norm = BoundaryNorm(boundaries, cmap.N)

    fig, ax = plt.subplots(figsize=(6.2, 6.4))
    im = ax.imshow(mat, aspect="auto", cmap=cmap, norm=norm, interpolation="none")

    # Annotate each cell with the score — small, since colour carries the same info
    for i in range(n_tasks):
        for j in range(n_conds):
            v = mat[i, j]
            if np.isnan(v):
                continue
            color = "white" if int(v) in (-1, 0, 2) else "black"
            ax.text(j, i, f"{int(v)}", ha="center", va="center",
                    color=color, fontsize=6.5, fontweight="bold")

    # Axes
    ax.set_xticks(range(n_conds))
    ax.set_xticklabels([CONDITION_LABELS[c] for c in CONDITION_ORDER], fontsize=10)
    ax.set_yticks(range(n_tasks))
    ax.set_yticklabels(task_ids, fontsize=7)
    ax.tick_params(axis="x", top=True, labeltop=True, bottom=False, labelbottom=False)

    # Category dividers and row-group labels
    categories = sorted({task_sort_key(t)[0] for t in task_ids})
    for category in categories:
        last_idx = max(i for i, t in enumerate(task_ids) if task_sort_key(t)[0] == category)
        if category != categories[-1]:
            ax.axhline(last_idx + 0.5, color="white", lw=2.5)
            ax.axhline(last_idx + 0.5, color="#222", lw=0.8, linestyle="--", alpha=0.6)

    # Outer cell grid (thin white lines)
    ax.set_xticks(np.arange(-0.5, n_conds, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, n_tasks, 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=0.8)
    ax.tick_params(which="minor", length=0)

    # Category annotations on left margin
    category_descr = {1: "Simple\nknowledge", 2: "Integrative /\nsurvey",
                  3: "Multi-hop", 4: "Graph traversal /\nquantitative"}
    for category in categories:
        idxs = [i for i, t in enumerate(task_ids) if task_sort_key(t)[0] == category]
        centre = (idxs[0] + idxs[-1]) / 2
        ax.text(-1.45, centre, f"Category {category}\n{category_descr.get(category,'')}",
                ha="right", va="center", fontsize=8, fontweight="bold",
                clip_on=False)

    # Legend — only show score categories observed in the data; stacked on the right
    from matplotlib.patches import Patch
    legend_scores = [s for s in SCORE_ORDER if s != -1]
    handles = [Patch(facecolor=SCORE_COLORS[s], edgecolor="white",
                     label=SCORE_LABELS[s]) for s in legend_scores]
    ax.legend(handles=handles, loc="center left",
              bbox_to_anchor=(1.04, 0.5), ncol=1, fontsize=9,
              frameon=False)

    ax.set_title("Score per task × condition",
                 fontsize=12, pad=20, loc="left")

    plt.tight_layout()
    plt.subplots_adjust(left=0.28, right=0.78)

    if args.out:
        base = Path(args.out)
    else:
        base = src.parent / "figure_task_heatmap"
    fig.savefig(base.with_suffix(".png"), dpi=200, bbox_inches="tight")
    fig.savefig(base.with_suffix(".pdf"), bbox_inches="tight")
    print(f"Wrote {base.with_suffix('.png')}")
    print(f"Wrote {base.with_suffix('.pdf')}")

    # Source data: the median score per task × condition plotted in each cell.
    csv_path = base.with_suffix(".csv")
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["task_id", "category"] + [CONDITION_LABELS[c] for c in CONDITION_ORDER])
        for i, tid in enumerate(task_ids):
            row = [tid, task_sort_key(tid)[0]]
            row += ["" if np.isnan(mat[i, j]) else int(mat[i, j]) for j in range(n_conds)]
            w.writerow(row)
    print(f"Wrote {csv_path}")


if __name__ == "__main__":
    main()
