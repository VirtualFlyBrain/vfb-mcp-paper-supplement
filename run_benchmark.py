"""
VFB MCP Benchmark Runner (Claude Code CLI version)

Runs the 30-task neuroscience battery under three conditions:
  1. Bare LLM   — no tools at all (empty MCP config, built-in tools disabled)
  2. LLM + MCP  — the VFB-MCP server's tools only
  3. LLM + web  — web search + fetch only (no MCP)

Each task is run N times per condition; the released benchmark used --reps 1.
Answers are saved as structured JSON (raw_results.json) and rendered into
per-condition scoring sheets for expert scoring.

Prerequisites (needed to run it — not needed to read the released outputs):
  - Claude Code CLI installed and authenticated
  - Network access to the public VFB-MCP endpoint (for the MCP condition)

Usage:
  python run_benchmark.py --condition all --reps 1       # the full released run
  python run_benchmark.py --tasks T1.1,T1.2 --reps 1     # quick test
  python run_benchmark.py --condition bare               # a single condition
"""

import json
import subprocess
import argparse
import tempfile
import time
from pathlib import Path
from datetime import datetime

# ── Configuration ──────────────────────────────────────────────────────────

# Condition-specific system prompts. Rather than one shared prompt, each
# condition gets a declarative prompt stating which resources the model does
# and does not have: the bare prompt explicitly forbids claiming tool/database/
# web access or inventing IDs, citations, or counts; the MCP and web prompts
# mandate using their respective tools and citing the source of every claim.

MCP_SYSTEM_PROMPT = (
    "Answer the following question about Drosophila neuroscience. "
    "You have access to Virtual Fly Brain (VFB) database tools and you MUST "
    "use them to ground your answer in current data. Always query the "
    "database first, then supplement with your training knowledge where "
    "needed. Do not answer from training knowledge alone when database "
    "tools are available. For every claim you make, state where the "
    "information comes from — the specific tool query you used, a "
    "publication (with full citation), or your general training knowledge. "
    "If you are uncertain or do not have a source, say so explicitly rather "
    "than guessing."
)

BARE_SYSTEM_PROMPT = (
    "Answer the following question about Drosophila neuroscience. "
    "You do NOT have access to any tools, databases, or the web — you "
    "cannot query FlyBase, Virtual Fly Brain, the Hemibrain, FAFB, "
    "FlyCircuit, PubMed, or any other resource. Do NOT claim to have "
    "queried or looked anything up, and do NOT invent citations, query "
    "results, numerical counts, synapse weights, or identifiers (such as "
    "FBbt_, FBgn_, FBal_, VFB_, or neuPrint body IDs) that you are not "
    "certain of from memory. Answer only from your training knowledge. "
    "For every claim, state the source: either \"general training "
    "knowledge\" or a specific publication you are confident about (with "
    "full citation). If you do not know or cannot recall a fact, say so "
    "explicitly rather than guessing."
)

WEB_SYSTEM_PROMPT = (
    "Answer the following question about Drosophila neuroscience. "
    "You have access to web search and web fetch tools and you MUST use "
    "them to ground your answer in current online sources. Search the "
    "web first, then fetch the most relevant pages, then supplement with "
    "your training knowledge where needed. Do not answer from training "
    "knowledge alone when web tools are available. For every claim you "
    "make, state where the information comes from — the specific URL "
    "you fetched, the search query you ran, a publication (with full "
    "citation), or your general training knowledge. If you are uncertain "
    "or do not have a source, say so explicitly rather than guessing."
)

MODEL = "opus"  # overridable via --model


# ── Run a single task via Claude Code CLI ──────────────────────────────────

# The VFB-MCP server exposes exactly three generic tools. The breadth of
# biological queries is handled by run_query's per-entity `query_type` values
# (e.g. SubclassesOf, PartsOf, NeuronsPartHere, Upstream/DownstreamClassConnectivity,
# ExpressionOverlapsHere, FindStocks, TransgeneExpressionHere, anatScRNAseqQuery),
# not by additional tools.
VFB_MCP_TOOLS = [
    "mcp__virtual-fly-brain__search_terms",
    "mcp__virtual-fly-brain__get_term_info",
    "mcp__virtual-fly-brain__run_query",
]


def _result_block_to_text(content):
    """Coerce a tool_result.content payload (str or list of blocks) to text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text":
                parts.append(b.get("text", ""))
            else:
                parts.append(json.dumps(b) if not isinstance(b, str) else b)
        return "\n".join(parts)
    return json.dumps(content) if content is not None else ""


def _parse_stream(stdout_text):
    """Parse the stream-json stdout into (answer, tool_trace, final, init).

    The CLI emits one JSON object per line:
      - {"type":"system","subtype":"init", "model":"claude-opus-4-7", ...}
      - {"type":"assistant", "message":{"content":[{"type":"text"|"tool_use"|"thinking", ...}], "usage":...}}
      - {"type":"user", "message":{"content":[{"type":"tool_result","tool_use_id":"...","content":...,"is_error":bool}]}}
      - {"type":"result", "subtype":"success", ...} (final)

    For each tool_use we record name/id/input, then look up the matching
    tool_result by id and attach result text + is_error so we can see
    whether the call actually executed or was denied. We also extract the
    init event so callers can persist the resolved model ID (the CLI
    resolves aliases like "opus" to a specific version like
    "claude-opus-4-7" — recording this prevents ambiguity if the alias
    flips between runs).
    """
    tool_trace = []
    results_by_id = {}
    answer = ""
    final = None
    init = None
    assistant_text_chunks = []

    for line in stdout_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            evt = json.loads(line)
        except json.JSONDecodeError:
            continue

        etype = evt.get("type")
        if etype == "system" and evt.get("subtype") == "init":
            init = evt
        elif etype == "assistant":
            blocks = (evt.get("message") or {}).get("content") or []
            for b in blocks:
                btype = b.get("type")
                if btype == "tool_use":
                    tool_trace.append({
                        "name": b.get("name"),
                        "id": b.get("id"),
                        "input": b.get("input"),
                    })
                elif btype == "text":
                    assistant_text_chunks.append(b.get("text", ""))
        elif etype == "user":
            blocks = (evt.get("message") or {}).get("content") or []
            if not isinstance(blocks, list):
                continue
            for b in blocks:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    tid = b.get("tool_use_id")
                    if tid:
                        text = _result_block_to_text(b.get("content"))
                        results_by_id[tid] = {
                            "is_error": bool(b.get("is_error")),
                            # Cap result text per call so a single huge
                            # tool result doesn't bloat raw_results.json.
                            "result_text": text[:4000] + (
                                f"\n…[truncated, full length {len(text)}]"
                                if len(text) > 4000 else ""
                            ),
                            "result_length": len(text),
                        }
        elif etype == "result":
            final = evt

    # Attach results to their corresponding tool_use entries.
    for entry in tool_trace:
        r = results_by_id.get(entry.get("id"))
        if r:
            entry["is_error"] = r["is_error"]
            entry["result_text"] = r["result_text"]
            entry["result_length"] = r["result_length"]
        else:
            entry["is_error"] = None  # no matching tool_result observed
            entry["result_text"] = None
            entry["result_length"] = None

    if final:
        answer = final.get("result") or "\n".join(assistant_text_chunks)
    else:
        answer = "\n".join(assistant_text_chunks)

    return answer, tool_trace, final, init


def run_claude(question, condition, model, empty_mcp_path, vfb_mcp_path):
    """Run a single question through Claude Code CLI.

    Args:
        question: The question to ask
        condition: "bare", "mcp", or "web"
        model: Model name (e.g., "opus")
        empty_mcp_path: Path to empty MCP config file (for bare condition)
        vfb_mcp_path: Path to VFB MCP config file (for mcp condition)

    Returns:
        dict with answer, telemetry. Telemetry includes:
          - tool_trace: list of {name, id, input} per tool_use block
          - tool_rounds: count of tool_use blocks
          - num_turns: from CLI result event
          - duration_ms / duration_api_ms: from CLI result event
          - wall_time_ms: subprocess wall time, includes setup/teardown
          - usage: {input_tokens, output_tokens, cache_read, cache_creation}
          - cost_usd: total_cost_usd from CLI result event
    """
    system_prompt = {
        "bare": BARE_SYSTEM_PROMPT,
        "mcp":  MCP_SYSTEM_PROMPT,
        "web":  WEB_SYSTEM_PROMPT,
    }[condition]

    cmd = [
        "claude",
        "-p",
        question,
        "--model", model,
        "--system-prompt", system_prompt,
        "--output-format", "stream-json",
        "--verbose",  # required when --output-format=stream-json
        "--no-session-persistence",
        # Use --strict-mcp-config for all conditions so we fully control
        # which MCP servers are available, regardless of user's local config
        "--strict-mcp-config",
        # Hard dollar cap per rep. Set generously to allow long graph-
        # reasoning questions without bounding model behaviour. The CLI
        # exits non-zero when the cap is hit; the runner parses the
        # already-emitted stream so the partial trace is preserved.
        "--max-budget-usd", "3.00",
    ]

    if condition == "bare":
        # No MCP, no built-in tools — pure training data
        cmd += [
            "--mcp-config", str(empty_mcp_path),
            "--tools", "",  # disable all built-in tools
        ]
    elif condition == "web":
        # Web search + fetch only. No MCP. No file/bash access (deliberately
        # so the model can't fall back on filesystem for spillover-style
        # bookkeeping; web answers come purely from search + fetched pages).
        cmd += [
            "--mcp-config", str(empty_mcp_path),
            "--tools", "WebSearch", "WebFetch",
            "--allowed-tools", "WebSearch", "WebFetch",
        ]
    else:
        # VFB-MCP only — whitelist just the MCP tools, no bash/file/web access
        cmd += ["--mcp-config", str(vfb_mcp_path), "--allowed-tools", *VFB_MCP_TOOLS]

    t0 = time.monotonic()
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,  # 10 min wall-clock cap per rep
        )
    except subprocess.TimeoutExpired:
        return {
            "answer": "[TIMEOUT: 10 minutes exceeded]",
            "wall_time_ms": int((time.monotonic() - t0) * 1000),
            "success": False,
        }
    except Exception as e:
        return {
            "answer": f"[EXCEPTION: {e}]",
            "wall_time_ms": int((time.monotonic() - t0) * 1000),
            "success": False,
        }
    wall_ms = int((time.monotonic() - t0) * 1000)

    # Always parse what we got, even on non-zero exit — many failure modes
    # (budget cap, output token cap) still emit a final result event before
    # the process exits non-zero, and the partial trace is the most useful
    # diagnostic.
    answer, tool_trace, final, init = _parse_stream(result.stdout)
    # Resolved model ID from the CLI's init event. The CLI resolves aliases
    # like "opus" to a specific version (e.g. "claude-opus-4-7") at request
    # time; persisting the resolved value on every rep prevents ambiguity if
    # the alias flips between runs.
    resolved_model = (init or {}).get("model")

    # Derived counts — separate domain queries (VFB-MCP / web) from
    # built-in/infrastructure tool use. The Claude Code CLI auto-spills
    # oversized MCP responses to disk and forces the agent to read them
    # back via Read/Grep/Bash, so raw tool_rounds conflates domain queries
    # with file-shuffling. Keeping both counts lets analysis report VFB
    # queries cleanly. For the web condition we also split out
    # `vfb_web_calls` — WebFetch calls against virtualflybrain.org —
    # because web search will sometimes return VFB pages, and we want to
    # see how often "web" actually means "reading VFB pages".
    def _is_vfb_web(call):
        if call.get("name") != "WebFetch":
            return False
        url = (call.get("input") or {}).get("url") or ""
        return "virtualflybrain.org" in url.lower()

    def _categorise(call):
        name = call.get("name")
        if name and name.startswith("mcp__virtual-fly-brain__"):
            return "vfb"
        if name in ("WebSearch", "WebFetch"):
            return "vfb_web" if _is_vfb_web(call) else "web"
        if name == "ToolSearch":
            return "cli"
        return "infra"

    cat_counts = {"vfb": 0, "web": 0, "vfb_web": 0, "infra": 0, "cli": 0}
    err_counts = {"vfb": 0, "web": 0, "vfb_web": 0, "infra": 0, "cli": 0}
    for c in tool_trace:
        cat = _categorise(c)
        cat_counts[cat] += 1
        if c.get("is_error"):
            err_counts[cat] += 1

    if result.returncode != 0:
        return {
            "answer": answer or f"[CLI ERROR: exit code {result.returncode}]\n{result.stderr[:1000]}",
            "model_alias": model,
            "resolved_model": resolved_model,
            "tool_trace": tool_trace,
            "tool_rounds": len(tool_trace),
            "vfb_calls": cat_counts["vfb"],
            "web_calls": cat_counts["web"],
            "vfb_web_calls": cat_counts["vfb_web"],
            "infra_calls": cat_counts["infra"],
            "cli_calls": cat_counts["cli"],
            "tool_errors_by_category": err_counts,
            "raw_stdout_tail": result.stdout[-8000:],
            "raw_stderr": result.stderr,
            "exit_code": result.returncode,
            "wall_time_ms": wall_ms,
            "success": False,
            **({"final_event": final} if final else {}),
        }

    out = {
        "answer": answer,
        "model_alias": model,
        "resolved_model": resolved_model,
        "tool_trace": tool_trace,
        "tool_rounds": len(tool_trace),
        "vfb_calls": cat_counts["vfb"],
        "web_calls": cat_counts["web"],
        "vfb_web_calls": cat_counts["vfb_web"],
        "infra_calls": cat_counts["infra"],
        "cli_calls": cat_counts["cli"],
        "tool_errors_by_category": err_counts,
        "wall_time_ms": wall_ms,
        "success": True,
    }
    if final:
        out["duration_ms"] = final.get("duration_ms")
        out["duration_api_ms"] = final.get("duration_api_ms")
        out["num_turns"] = final.get("num_turns")
        out["cost_usd"] = final.get("total_cost_usd")
        usage = final.get("usage") or {}
        out["usage"] = {
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "cache_read_input_tokens": usage.get("cache_read_input_tokens"),
            "cache_creation_input_tokens": usage.get("cache_creation_input_tokens"),
        }
    return out


# ── Scoring Sheets ─────────────────────────────────────────────────────────

SCORING_GUIDE = """<!--
SCORING GUIDE
Replace SCORE with: -1 (fabricated) | 0 (incorrect) | 1 (generally correct) | 2 (precisely correct)
Replace FLAG with: yes | no
  -1 = answer dominated by false specifics (invented neurons, fake citations, made-up numbers)
   0 = wrong, but from genuine errors not fabrication
   1 = qualitatively right, consistent with literature, but lacks specifics
   2 = specific, quantitative, verifiable against current VFB data
  PF = partial fabrication: answer is overall correct but has a fabricated detail
  LD = literature and VFB database disagree on this question
-->"""


def create_scoring_sheets(results, output_dir, task_ids):
    """Create per-condition scoring sheets (unblinded).

    Generates one directory per condition that has data, e.g.:
      scoring_sheets/bare/   scoring_sheets/mcp/   scoring_sheets/web/

    Per the protocol, assessors score each condition's sheets as a block
    rather than side by side, to avoid direct cross-condition anchoring.
    """
    condition_labels = {"bare": "Bare LLM", "mcp": "LLM + MCP", "web": "LLM + Web"}
    # Generate sheets only for conditions that actually have any data —
    # so a bare-only re-run doesn't pave over existing mcp/web sheets.
    present_conditions = [c for c in condition_labels
                          if any(f"{tid}_{c}" in results for tid in task_ids)]
    for condition in present_conditions:
        condition_dir = output_dir / "scoring_sheets" / condition
        condition_dir.mkdir(parents=True, exist_ok=True)

        for task_id in task_ids:
            result = results.get(f"{task_id}_{condition}")
            if not result:
                continue

            question = result.get("question", "")
            reps = result.get("repetitions", [])

            label = condition_labels[condition]
            lines = [
                f"# Scoring Sheet: {task_id} ({label})\n",
                SCORING_GUIDE + "\n",
                f"## Question\n{question}\n",
                "---\n",
            ]

            for i, rep in enumerate(reps, 1):
                answer = rep.get("answer", "[NO ANSWER]")
                lines.append(f"### Rep {i}\n\n{answer}\n")
                lines.append(f"**Score {i}:** SCORE")
                lines.append(f"**PF flag {i}:** FLAG")
                lines.append(f"**Notes {i}:**\n\n")

            lines.append("---\n")
            lines.append("## LD flag (literature-data discrepancy): FLAG")
            lines.append("## LD notes:\n")

            with open(condition_dir / f"{task_id}_scoring.md", "w") as f:
                f.write("\n".join(lines))

    print(f"  Scoring sheets saved to {output_dir}/scoring_sheets/")
    print(f"    Score each condition folder as a block: bare/, mcp/, web/")



# ── Main ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="VFB MCP Benchmark Runner")
    parser.add_argument(
        "--tasks", type=str, default=None,
        help="Comma-separated task IDs to run (e.g., T1.1,T1.2). Default: all.",
    )
    parser.add_argument(
        "--reps", type=int, default=3,
        help="Repetitions per condition. Default: 3.",
    )
    parser.add_argument(
        "--model", type=str, default="opus",
        help="Model alias or full name. Default: opus.",
    )
    parser.add_argument(
        "--condition", type=str, default="both",
        choices=["bare", "mcp", "web", "both", "all"],
        help=("Which condition(s) to run. 'all' = bare+mcp+web (the three "
              "released conditions). 'both' = bare+mcp."),
    )
    parser.add_argument(
        "--output-dir", type=str, default=None,
        help="Output directory. Default: results/<timestamp>.",
    )
    args = parser.parse_args()

    # Load questions
    questions_path = Path(__file__).parent / "questions.json"
    with open(questions_path) as f:
        all_questions = json.load(f)

    # Filter tasks
    if args.tasks:
        task_ids = set(args.tasks.split(","))
        questions = [q for q in all_questions if q["id"] in task_ids]
        if not questions:
            print(f"No matching tasks found for: {args.tasks}")
            return
    else:
        questions = all_questions

    # Setup output directory
    if args.output_dir:
        output_dir = Path(args.output_dir)
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = Path(__file__).parent / "results" / timestamp
    output_dir.mkdir(parents=True, exist_ok=True)

    # Create MCP config files
    empty_mcp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, prefix="empty_mcp_"
    )
    json.dump({"mcpServers": {}}, empty_mcp)
    empty_mcp.close()
    empty_mcp_path = Path(empty_mcp.name)

    vfb_mcp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, prefix="vfb_mcp_"
    )
    json.dump({
        "mcpServers": {
            "virtual-fly-brain": {
                "type": "http",
                "url": "https://vfb3-mcp.virtualflybrain.org",
                "tools": ["*"]
            }
        }
    }, vfb_mcp)
    vfb_mcp.close()
    vfb_mcp_path = Path(vfb_mcp.name)

    # Save run metadata
    run_meta = {
        "model": args.model,
        "reps": args.reps,
        "condition": args.condition,
        "tasks": [q["id"] for q in questions],
        "timestamp": datetime.now().isoformat(),
        "bare_system_prompt": BARE_SYSTEM_PROMPT,
        "mcp_system_prompt": MCP_SYSTEM_PROMPT,
        "web_system_prompt": WEB_SYSTEM_PROMPT,
    }
    with open(output_dir / "run_metadata.json", "w") as f:
        json.dump(run_meta, f, indent=2)

    # Check if there are existing results to merge with
    raw_path = output_dir / "raw_results.json"
    if raw_path.exists():
        with open(raw_path) as f:
            all_results = json.load(f)
        print(f"Loaded {len(all_results)} existing results from {raw_path}")
    else:
        all_results = {}

    # Run benchmark
    conditions_to_run = {
        "both": ["bare", "mcp"],
        "all":  ["bare", "mcp", "web"],
    }.get(args.condition, [args.condition])

    condition_labels = {"bare": "Bare LLM", "mcp": "LLM + MCP", "web": "LLM + Web"}
    for condition in conditions_to_run:
        label = condition_labels.get(condition, condition)
        print(f"\n{'='*60}")
        print(f"CONDITION: {label}")
        print(f"{'='*60}")

        for q in questions:
            task_id = q["id"]
            result_key = f"{task_id}_{condition}"

            # Skip if already done
            if result_key in all_results:
                print(f"\n  {task_id}: already done, skipping")
                continue

            print(f"\n  {task_id}: {q['title']}")
            print(f"    Q: {q['question'][:80]}...")

            reps = []
            for rep in range(args.reps):
                print(f"    Rep {rep+1}/{args.reps}...", end=" ", flush=True)
                result = run_claude(
                    q["question"], condition, args.model,
                    empty_mcp_path, vfb_mcp_path,
                )
                reps.append(result)
                status = "OK" if result.get("success") else "FAIL"
                answer_preview = result["answer"][:80].replace("\n", " ")
                cost = result.get("cost_usd")
                wall_s = (result.get("wall_time_ms") or 0) / 1000
                vfb = result.get("vfb_calls")
                web = result.get("web_calls")
                vfb_web = result.get("vfb_web_calls")
                infra = result.get("infra_calls")
                cli = result.get("cli_calls")
                errs = sum((result.get("tool_errors_by_category") or {}).values())
                tele = []
                if cost is not None:
                    tele.append(f"${cost:.4f}")
                pieces = []
                if vfb:     pieces.append(f"{vfb}vfb")
                if web:     pieces.append(f"{web}web")
                if vfb_web: pieces.append(f"{vfb_web}vfb_web")
                if infra:   pieces.append(f"{infra}infra")
                if cli:     pieces.append(f"{cli}cli")
                if errs:    pieces.append(f"{errs}err")
                if pieces:
                    tele.append("/".join(pieces))
                tele.append(f"{wall_s:.1f}s")
                print(f"{status} [{' '.join(tele)}]: {answer_preview}...")

            all_results[result_key] = {
                "task_id": task_id,
                "question": q["question"],
                "condition": condition,
                "repetitions": reps,
            }

            # Save after each task (in case of interruption)
            with open(raw_path, "w") as f:
                json.dump(all_results, f, indent=2, default=str)

    # Clean up temp files
    empty_mcp_path.unlink(missing_ok=True)
    vfb_mcp_path.unlink(missing_ok=True)

    # Generate scoring sheets for completed conditions
    task_ids = [q["id"] for q in questions]
    has_any = any(
        f"{tid}_{c}" in all_results
        for tid in task_ids for c in ["bare", "mcp"]
    )

    if has_any:
        print(f"\n{'='*60}")
        print("Generating scoring sheets...")
        create_scoring_sheets(all_results, output_dir, task_ids)

    # Summary
    print(f"\n{'='*60}")
    print("Benchmark run complete!")
    print(f"  Tasks: {len(questions)}")
    print(f"  Condition(s): {args.condition}")
    print(f"  Reps: {args.reps}")
    print(f"  Output: {output_dir}")
    print(f"\nNext steps:")
    print(f"  1. Score the sheets in each condition folder (bare/, mcp/, web/)")
    print(f"  2. Run: python3 analyse_results.py {output_dir}")


if __name__ == "__main__":
    main()
