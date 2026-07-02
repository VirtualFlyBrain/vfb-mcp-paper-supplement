[![DOI](https://zenodo.org/badge/1287608762.svg)](https://doi.org/10.5281/zenodo.21143107)
# Supplementary data and code — VFB-MCP paper

Supplementary materials for the paper on exposing **Virtual Fly Brain (VFB)** — an
expert-curated, ontology-backed *Drosophila* neuroscience knowledgebase — to large
language models via the **Model Context Protocol (MCP)**, benchmarked on a 30-task battery.

This repository contains everything needed to reproduce the benchmark statistics and
the three data figures (Figures 2–4) from the raw expert scores.

## Contents

| Path | Description |
| --- | --- |
| `task_battery.md` | The 30-task evaluation battery (4 complexity categories) with the full scoring rubric, per-task questions, expected MCP tool chains, and ground-truth verification notes. |
| `questions.json` | Machine-readable list of the 30 benchmark questions. |
| `scoring/mark-scheme/` | Per-task ground-truth mark schemes used by the domain expert during scoring (30 files). |
| `run_benchmark.py` | The benchmark runner: dispatches each task to the Claude Code CLI under the three conditions (bare / MCP / web), records answers, and generates blank scoring sheets. Provided for transparency (see note below). |
| `scoring/bare/`, `scoring/mcp/`, `scoring/web/` | Raw per-repetition expert scores for the three conditions — Bare LLM, LLM + MCP, LLM + Web — one filled scoring sheet per task (30 each). This is the underlying data behind every reported number. |
| `scoring/parsed_scores.json` | Scores parsed out of the scoring sheets (output of `analyse_results.py`; input to the figures). |
| `scoring/statistics.json` | Computed summary statistics and statistical tests (output of `analyse_results.py`). |
| `analyse_results.py` | Parses the scoring sheets → `parsed_scores.json` + `statistics.json`. |
| `figures/figure-2-score-heatmap.py` → `figures/figure-2-score-heatmap.{png,pdf,csv}` | Renders the per-task × condition score heatmap (Figure 2) from `parsed_scores.json`. The `.csv` is the figure source data (median score per task × condition). |
| `figures/figure-3-precise-correct.py` → `figures/figure-3-precise-correct.{png,pdf,csv}` | Renders the precise-correct rate per condition, by category, with Wilson 95% CIs (Figure 3). The `.csv` is the figure source data (per-category precise counts, %, and CIs). |
| `figures/figure-4-pf-rate.py` → `figures/figure-4-pf-rate.{png,pdf,csv}` (+ `figure-4-pf-rate-mcnemar.csv`) | Renders the partial-fabrication (PF) rate per condition across all 30 tasks, with pairwise McNemar tests (Figure 4). Source data: PF rates + CIs (`.csv`) and the pairwise McNemar p-values (`-mcnemar.csv`). |

## Figures

The three data figures below are generated from the raw expert scores by the scripts in
`figures/` (see [Reproducing the results](#reproducing-the-results)). PNGs are shown inline;
vector PDFs are linked for each. Numbering matches the main article (Figure 1 is the
architecture diagram, which is not generated here).

**Figure 2 — Score per task × condition** ([PDF](figures/figure-2-score-heatmap.pdf))

![Figure 2: per-task × condition score heatmap](figures/figure-2-score-heatmap.png)

**Figure 3 — Precise-correct rate per condition, by category** ([PDF](figures/figure-3-precise-correct.pdf))

![Figure 3: rate of precisely-correct answers per condition](figures/figure-3-precise-correct.png)

**Figure 4 — Partial-fabrication (PF) rate per condition** ([PDF](figures/figure-4-pf-rate.pdf))

![Figure 4: partial-fabrication rate per condition](figures/figure-4-pf-rate.png)

## Scoring scale

Each answer is scored on a 4-point ordinal scale by a domain expert:

- **−1 Fabricated** — dominated by false specifics (invented neurons, non-existent drivers, fabricated citations/counts).
- **0 Incorrect** — wrong from genuine error or lack of knowledge, but not fabricated (includes refusals / vague non-answers).
- **1 Generally correct** — qualitatively right, consistent with the literature, but lacking verifiable specificity.
- **2 Precisely correct** — quantitatively right and verifiable against current VFB data (correct identifiers / numbers / relationships).

Two independent flags are also recorded: **PF** (partial fabrication in an otherwise-correct answer) and
**LD** (a literature–data discrepancy, a property of the question). See `task_battery.md` for full definitions.

## Reproducing the results

Requires Python 3.9+.

```bash
pip install -r requirements.txt
```

### Step 0 (optional): regenerate the raw answers

This step is provided for transparency and is **not** needed to reproduce the
statistics or figures — the scored answers are already included under `scoring/`.
Running it requires the [Claude Code CLI](https://docs.claude.com/en/docs/claude-code)
installed and authenticated, plus network access to the public VFB-MCP endpoint.
The released benchmark was a single-repetition sweep of all three conditions:

```bash
python3 run_benchmark.py --condition all --reps 1
```

`run_benchmark.py` writes `raw_results.json` and *blank* scoring sheets (with a
`<!-- SCORING GUIDE -->` template and `SCORE`/`FLAG` placeholders). The sheets in
`scoring/{bare,mcp,web}/` are the **filled and lightly copy-edited** versions of
those templates (guide comment removed, scores/flags/notes completed by the expert).

### Reproduce the statistics and figures

```bash
# 1. Parse the raw scoring sheets → parsed_scores.json + statistics.json,
#    and print the full statistical report (Friedman omnibus + Holm-corrected
#    pairwise Wilcoxon tests + the pre-specified Category-4 MCP-vs-Web test).
python3 analyse_results.py scoring

# 2. Render the figures (PNG + PDF) into figures/, numbered to match the paper.
#    Each script shares the base name of the figure it produces.
python3 figures/figure-2-score-heatmap.py   scoring/parsed_scores.json --out figures/figure-2-score-heatmap    # Figure 2 — score heatmap
python3 figures/figure-3-precise-correct.py scoring/parsed_scores.json --out figures/figure-3-precise-correct   # Figure 3 — precise-correct rate
python3 figures/figure-4-pf-rate.py         scoring/parsed_scores.json --out figures/figure-4-pf-rate           # Figure 4 — PF rate per condition
```

Step 1 regenerates `scoring/parsed_scores.json` and `scoring/statistics.json`; step 2
regenerates the figure PNGs, PDFs, and source-data CSVs in `figures/`. The versions committed here are the
exact artifacts used in the paper, so re-running should reproduce them. (Figure numbers
match the main article; Figure 1 is the architecture diagram and is not generated here.)

## Citation

If you use this benchmark or these data, please cite the paper (see the main article for
full details). A citable archive of this repository is available via its DOI (see the
repository's release / Zenodo record).

## License

This work — data, scoring sheets, task battery, and code — is licensed under the
**Creative Commons Attribution 4.0 International (CC BY 4.0)** license, matching the
open-access license of the paper. See [`LICENSE`](LICENSE) for the full text, or
<https://creativecommons.org/licenses/by/4.0/>. You are free to share and adapt the
material for any purpose, provided you give appropriate credit by citing the paper.
