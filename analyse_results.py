"""
VFB MCP Benchmark Analysis

Parses the expert-scored sheets and computes summary statistics and tests.

Usage:
  python3 analyse_results.py scoring

where `scoring/` contains the per-condition subdirectories bare/, mcp/, web/
(each holding the filled T*_scoring.md sheets). Writes parsed_scores.json and
statistics.json into that directory and prints a full report to stdout.
"""

import json
import re
import argparse
from pathlib import Path
from collections import defaultdict


def parse_scoring_sheet(filepath):
    """Parse a filled-in scoring sheet to extract per-rep scores and flags."""
    text = filepath.read_text()
    # Strip markdown bold markers before parsing
    stripped = text.replace("*", "")

    result = {"task_id": filepath.stem.replace("_scoring", "")}

    # Extract per-rep scores: "Score 1: 2", "Score 2: -1", etc.
    result["scores"] = []
    result["pf"] = []

    for rep in range(1, 10):  # support up to 9 reps
        score_match = re.search(
            rf"Score {rep}:\s*(-?[012])", stripped
        )
        pf_match = re.search(
            rf"PF flag {rep}:\s*(yes|no)", stripped,
            re.IGNORECASE,
        )
        if score_match:
            result["scores"].append(int(score_match.group(1)))
        if pf_match:
            result["pf"].append(
                pf_match.group(1).lower() == "yes"
            )

    # Extract LD flag
    ld = re.search(r"LD flag.*?:\s*(yes|no)", stripped, re.IGNORECASE)
    result["ld"] = ld.group(1).lower() == "yes" if ld else None

    # Extract LD notes
    ld_notes = re.search(r"LD notes:\s*\n(.*?)$", stripped, re.DOTALL)
    result["ld_notes"] = ld_notes.group(1).strip() if ld_notes else ""

    return result


def median(lst):
    """Compute median of a list."""
    if not lst:
        return None
    s = sorted(lst)
    n = len(s)
    if n % 2 == 1:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2]) / 2


def mean(lst):
    """Compute mean of a list."""
    return sum(lst) / len(lst) if lst else 0


def get_category(task_id):
    """Extract category number from task ID."""
    return int(task_id.split(".")[0].replace("T", ""))


def score_dist(lst):
    """Count score distribution."""
    counts = {-1: 0, 0: 0, 1: 0, 2: 0}
    for v in lst:
        rounded = round(v)
        counts[rounded] = counts.get(rounded, 0) + 1
    return counts


def compute_statistics(data):
    """Compute summary statistics using median score per task."""
    conditions = list(data.keys())  # supports bare / mcp / web (any subset)
    stats = {
        "overall": {c: [] for c in conditions},
        # Task-keyed medians, used to build index-aligned vectors for the paired
        # tests (so position i is the same task in every condition). Not saved.
        "overall_by_task": {c: {} for c in conditions},
        "per_category": defaultdict(lambda: {c: [] for c in conditions}),
        "all_rep_scores": {c: [] for c in conditions},
        "fabrication": {c: 0 for c in conditions},
        "partial_fabrication": {c: 0 for c in conditions},
        "consistency": {c: [] for c in conditions},
        "ld_count": 0,
        "ld_tasks": [],
        "n_tasks": 0,
        "_conditions": conditions,
    }

    # Collect all task IDs across conditions
    all_task_ids = set()
    for condition in ["bare", "mcp", "web"]:
        for task_id in data.get(condition, {}):
            all_task_ids.add(task_id)
    stats["n_tasks"] = len(all_task_ids)

    for task_id in sorted(all_task_ids):
        category = get_category(task_id)

        # Check LD from any condition (it's a property of the question)
        for condition in ["bare", "mcp", "web"]:
            task_data = data.get(condition, {}).get(task_id)
            if task_data and task_data.get("ld"):
                if task_id not in stats["ld_tasks"]:
                    stats["ld_count"] += 1
                    stats["ld_tasks"].append(task_id)

        for condition in ["bare", "mcp", "web"]:
            task_data = data.get(condition, {}).get(task_id)
            if not task_data:
                continue

            scores = task_data.get("scores", [])
            pf_flags = task_data.get("pf", [])

            if not scores:
                continue

            # Median score as summary statistic
            med = median(scores)
            stats["overall"][condition].append(med)
            stats["overall_by_task"][condition][task_id] = med
            stats["per_category"][category][condition].append(med)

            # All individual rep scores
            stats["all_rep_scores"][condition].extend(scores)

            # Fabrication: tasks where median is -1
            if med <= -1:
                stats["fabrication"][condition] += 1

            # Partial fabrication: any PF flag in any rep
            if any(pf_flags):
                stats["partial_fabrication"][condition] += 1

            # Consistency: score range across reps
            if len(scores) > 1:
                score_range = max(scores) - min(scores)
                stats["consistency"][condition].append(score_range)

    return stats


CONDITION_LABELS = {"bare": "Bare LLM", "mcp": "LLM+MCP", "web": "LLM+Web"}


def print_report(stats):
    """Print a human-readable report."""
    conditions = stats["_conditions"]

    print("\n" + "=" * 60)
    print("BENCHMARK RESULTS")
    print("=" * 60)

    print(f"\nTasks scored: {stats['n_tasks']}")
    print(f"Conditions:   {', '.join(CONDITION_LABELS.get(c,c) for c in conditions)}")
    print(f"LD (literature-data discrepancy) cases: {stats['ld_count']}")
    if stats["ld_tasks"]:
        print(f"  LD tasks: {', '.join(stats['ld_tasks'])}")

    print("\n── Overall (median score per task) ──")
    for cond in conditions:
        scores = stats["overall"][cond]
        label = CONDITION_LABELS.get(cond, cond)
        if scores:
            dist = score_dist(scores)
            print(f"  {label:9}: mean={mean(scores):>5.2f}  median={median(scores):>4}  "
                  f"[-1:{dist[-1]} 0:{dist[0]} 1:{dist[1]} 2:{dist[2]}]  n={len(scores)}")
        else:
            print(f"  {label}: no data")

    print("\n── Per Category (median score per task) ──")
    for category in sorted(stats["per_category"].keys()):
        print(f"\n  Category {category}:")
        for cond in conditions:
            scores = stats["per_category"][category][cond]
            label = CONDITION_LABELS.get(cond, cond)
            if scores:
                n = len(scores)
                dist = score_dist(scores)
                print(f"    {label:9} (n={n:>2}): mean={mean(scores):>5.2f}  "
                      f"[-1:{dist[-1]} 0:{dist[0]} 1:{dist[1]} 2:{dist[2]}]")

    print("\n── Fabrication ──")
    n = stats["n_tasks"]
    for cond in conditions:
        label = CONDITION_LABELS.get(cond, cond)
        fab = stats["fabrication"][cond]
        pf = stats["partial_fabrication"][cond]
        print(f"  {label:9}: {fab}/{n} fabricated (median -1), "
              f"{pf}/{n} with partial fabrication in any rep")

    print("\n── Consistency (score range across reps) ──")
    for cond in conditions:
        label = CONDITION_LABELS.get(cond, cond)
        ranges = stats["consistency"][cond]
        if ranges:
            perfect = sum(1 for r in ranges if r == 0)
            print(f"  {label:9}: mean range={mean(ranges):.2f}, "
                  f"{perfect}/{len(ranges)} tasks with identical scores across reps")

    # All-rep score distributions
    print("\n── All Rep Scores (individual repetitions) ──")
    for cond in conditions:
        label = CONDITION_LABELS.get(cond, cond)
        scores = stats["all_rep_scores"][cond]
        if scores:
            dist = score_dist(scores)
            print(f"  {label:9} (n={len(scores)}): "
                  f"[-1:{dist[-1]} 0:{dist[0]} 1:{dist[1]} 2:{dist[2]}]")

    # Friedman omnibus, then pairwise Wilcoxon signed-rank post-hoc tests with
    # multiple-comparisons correction (Bonferroni, Holm, Benjamini-Hochberg FDR).
    # Friedman tests the global null that all conditions share an identical
    # distribution; the pairwise Wilcoxon tests are conducted only if the
    # omnibus is significant.
    friedman_result = None
    prespec_result = None

    # Paired tests require that every condition was scored on the SAME set of
    # tasks. This should always hold; if it doesn't, positional pairing would be
    # meaningless, so we warn and refuse to run the tests rather than emit
    # silently mis-paired numbers.
    by_task = stats["overall_by_task"]
    task_sets = {c: set(by_task[c]) for c in conditions}
    common = set.intersection(*task_sets.values()) if task_sets else set()
    all_match = bool(task_sets) and all(task_sets[c] == common for c in conditions)
    if not all_match:
        print("\n⚠ WARNING: conditions do not cover the same set of tasks — "
              "paired statistical tests require matched tasks and will be skipped.")
        for c in conditions:
            extra = sorted(task_sets[c] - common)
            if extra:
                print(f"    {CONDITION_LABELS.get(c, c)}: unmatched tasks {extra}")
        return friedman_result, prespec_result

    # Shared task IDs in a stable order — the common index basis for every
    # paired vector below, so position i refers to the same task in each list.
    ordered_tasks = sorted(common)
    aligned = {c: [by_task[c][t] for t in ordered_tasks] for c in conditions}

    try:
        from scipy import stats as scipy_stats
        from itertools import combinations

        # Friedman omnibus across all conditions (paired by task).
        all_scores = [aligned[c] for c in conditions]
        if len(ordered_tasks) > 0 and len(conditions) >= 3:
            chi2, p_omni = scipy_stats.friedmanchisquare(*all_scores)
            df_omni = len(conditions) - 1
            friedman_result = {"chi2": float(chi2),
                               "df": df_omni,
                               "p": float(p_omni),
                               "n_tasks": len(all_scores[0]),
                               "k_conditions": len(conditions)}
            print(f"\n── Friedman omnibus (k={len(conditions)} conditions, "
                  f"n={len(all_scores[0])} tasks) ──")
            print(f"  χ²({df_omni}) = {chi2:.3f}, p = {p_omni:.3e}")
            if p_omni < 0.05:
                print(f"  Reject global null at α=0.05 → proceed to pairwise post-hoc tests.")
            else:
                print(f"  Cannot reject global null — pairwise tests below are exploratory only.")

        raw = []  # collect (label, W, p_raw)
        for a, b in combinations(conditions, 2):
            sa = aligned[a]
            sb = aligned[b]
            la = CONDITION_LABELS.get(a, a)
            lb = CONDITION_LABELS.get(b, b)
            label = f"{la} vs {lb}"
            if len(sa) > 0:
                diffs = [y - x for x, y in zip(sa, sb)]
                if any(d != 0 for d in diffs):
                    stat, p = scipy_stats.wilcoxon(sa, sb)
                    raw.append((label, stat, p))
                else:
                    print(f"  {label}: identical medians — no test needed")

        if raw:
            m = len(raw)
            alpha = 0.05
            # Sort ascending by raw p — the ordering both Holm and BH operate on.
            indexed = sorted(range(m), key=lambda i: raw[i][2])

            # Holm–Bonferroni step-down adjusted p-values (the primary correction).
            # Holm uniformly dominates single-step Bonferroni: it controls the same
            # FWER but multiplies the k-th smallest raw p by (m − k + 1) rather than
            # by m for all, so it never rejects fewer hypotheses. Monotonicity is
            # enforced via a running maximum so adjusted p-values are non-decreasing.
            holm_adj = [None] * m
            running_max = 0.0
            for rank, idx in enumerate(indexed, 1):
                p = raw[idx][2]
                val = min((m - rank + 1) * p, 1.0)
                running_max = max(running_max, val)
                holm_adj[idx] = running_max

            # Benjamini–Hochberg FDR adjusted p-values (secondary robustness check;
            # controls FDR rather than FWER). Enforced monotone from largest p down.
            bh_adj = [None] * m
            running_min = 1.0
            for rank, idx in reversed(list(enumerate(indexed, 1))):
                p = raw[idx][2]
                val = min(p * m / rank, 1.0)
                running_min = min(running_min, val)
                bh_adj[idx] = running_min

            print(f"\n── Pairwise Wilcoxon signed-rank tests, multiple-comparisons corrected ──")
            print(f"  m = {m} pairwise tests; α = {alpha}")
            print(f"  FWER without correction would be ~{1 - (1 - alpha)**m:.3f}")
            print(f"  Primary correction: Holm–Bonferroni (uniformly more powerful than")
            print(f"  single-step Bonferroni at the same FWER). Bonferroni shown for reference;")
            print(f"  BH-FDR shown as a secondary FDR-controlling robustness check.")
            print()
            print(f"  {'comparison':28} {'W':>6} {'p (raw)':>10} {'p (Holm)':>11} {'reject':>7} {'p (Bonf)':>11} {'p (BH-FDR)':>11}")
            print(f"  {'-'*88}")
            pairwise = []
            for i, (label, W, p) in enumerate(raw):
                bonf = min(p * m, 1.0)
                holm = holm_adj[i]
                bh = bh_adj[i]
                reject = '✓' if holm < alpha else '·'
                print(f"  {label:28} {W:>6.1f} {p:>10.6f} {holm:>11.6f} {reject:>7} {bonf:>11.6f} {bh:>11.6f}")
                pairwise.append({
                    "comparison": label,
                    "W": float(W),
                    "p_raw": float(p),
                    "p_holm": float(holm),
                    "p_bonferroni": float(bonf),
                    "p_bh_fdr": float(bh),
                    "reject_holm_at_0.05": bool(holm < alpha),
                })
            print()
            print(f"  reject column: ✓ = reject H0 at α={alpha} under Holm; · = cannot reject")
            if friedman_result is not None:
                friedman_result["pairwise_wilcoxon"] = pairwise
                friedman_result["pairwise_correction"] = "Holm-Bonferroni (primary)"

        # Pre-specified post-hoc: MCP vs Web on Category 4.
        # Single test, motivated by the architectural hypothesis that MCP
        # advantage concentrates where entity-precise quantitation matters
        # (graph traversal / quantitative tasks). No multi-comp correction
        # because this is one pre-specified comparison.
        if "mcp" in conditions and "web" in conditions:
            cat4_tasks = [t for t in ordered_tasks if get_category(t) == 4]
            cat4_mcp = [by_task["mcp"][t] for t in cat4_tasks]
            cat4_web = [by_task["web"][t] for t in cat4_tasks]
            if len(cat4_mcp) == len(cat4_web) and len(cat4_mcp) >= 5 \
               and any(m != w for m, w in zip(cat4_mcp, cat4_web)):
                W, p = scipy_stats.wilcoxon(cat4_mcp, cat4_web)
                mcp_wins = sum(m > w for m, w in zip(cat4_mcp, cat4_web))
                ties = sum(m == w for m, w in zip(cat4_mcp, cat4_web))
                web_wins = sum(w > m for m, w in zip(cat4_mcp, cat4_web))
                prespec_result = {
                    "comparison": "MCP vs Web, Category 4 (graph traversal / quantitative)",
                    "test": "Wilcoxon signed-rank (two-sided)",
                    "n": len(cat4_mcp),
                    "mcp_higher": mcp_wins,
                    "ties": ties,
                    "web_higher": web_wins,
                    "W": float(W),
                    "p": float(p),
                    "correction": "none (single pre-specified test)",
                    "rationale": ("Pre-specified post-hoc test of the architecturally "
                                  "load-bearing claim that MCP > Web on tasks requiring "
                                  "entity-precise quantitation. One test, no multi-comp "
                                  "correction.")
                }
                print(f"\n── Pre-specified post-hoc: MCP vs Web, Category 4 ──")
                print(f"  n = {len(cat4_mcp)} tasks; MCP higher: {mcp_wins}, "
                      f"ties: {ties}, Web higher: {web_wins}")
                print(f"  Wilcoxon W = {W:.1f}, p = {p:.4f}")
                decision = "Reject H0" if p < 0.05 else "Fail to reject H0"
                print(f"  {decision} at α=0.05 (single pre-specified test, no correction).")
    except ImportError:
        print("\n  (Install scipy for statistical tests: pip3 install scipy)")

    return friedman_result, prespec_result


def main():
    parser = argparse.ArgumentParser(description="Analyse VFB MCP benchmark results")
    parser.add_argument(
        "results_dir", type=str,
        help="Either a results directory (containing scoring_sheets/{bare,mcp,web}/) "
             "OR a directory that directly contains the {bare,mcp,web} condition subdirs",
    )
    args = parser.parse_args()

    results_dir = Path(args.results_dir)

    # Accept either layout: <dir>/scoring_sheets/<cond>/ or <dir>/<cond>/ directly
    if (results_dir / "scoring_sheets").exists():
        sheets_dir = results_dir / "scoring_sheets"
    elif any((results_dir / c).exists() for c in ("bare", "mcp", "web")):
        sheets_dir = results_dir
    else:
        print(f"Error: scoring sheets not found at {results_dir} or {results_dir}/scoring_sheets")
        return

    # Parse scoring sheets from each condition directory
    data = {}
    for condition in ["bare", "mcp", "web"]:
        condition_dir = sheets_dir / condition
        if not condition_dir.exists():
            print(f"  Warning: {condition_dir} not found, skipping {condition}")
            continue

        data[condition] = {}
        for sheet_path in sorted(condition_dir.glob("*_scoring.md")):
            parsed = parse_scoring_sheet(sheet_path)
            if parsed["scores"]:
                data[condition][parsed["task_id"]] = parsed
            else:
                print(f"  Warning: {sheet_path.name} has no scores, skipping")

        print(f"Parsed {len(data[condition])} {condition} scoring sheets")

    if not any(data.values()):
        print("No scored sheets found. Have assessors filled them in?")
        return

    # Save parsed data
    with open(results_dir / "parsed_scores.json", "w") as f:
        json.dump(data, f, indent=2)

    # Compute and print statistics
    stats = compute_statistics(data)
    friedman_result, prespec_result = print_report(stats)

    # Save stats (convert defaultdict for JSON)
    stats_out = dict(stats)
    stats_out.pop("overall_by_task", None)  # internal pairing helper; not persisted
    stats_out["per_category"] = {str(k): dict(v) for k, v in stats["per_category"].items()}
    if friedman_result is not None:
        stats_out["friedman"] = friedman_result
    if prespec_result is not None:
        stats_out["prespecified_posthoc"] = prespec_result
    with open(results_dir / "statistics.json", "w") as f:
        json.dump(stats_out, f, indent=2)

    print(f"\nResults saved to {results_dir}/")


if __name__ == "__main__":
    main()
