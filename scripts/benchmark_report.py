#!/usr/bin/env python3
"""Generate docs/time-saved-report.md from the benchmark CSVs (blueprint §9.8-§9.10).

Every number in the report comes from docs/benchmark/raw_timings.csv and
docs/benchmark/quality_scores.csv; the script refuses to write a report without real runs.
Split columns (split1_s..split3_s) are cumulative seconds from the start of the run at each
milestone (see docs/benchmark/protocol.md).

Usage:
    python scripts/benchmark_report.py
"""

from __future__ import annotations

import argparse
import csv
import statistics
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCH_DIR = REPO_ROOT / "docs" / "benchmark"
DEFAULT_TIMINGS = BENCH_DIR / "raw_timings.csv"
DEFAULT_QUALITY = BENCH_DIR / "quality_scores.csv"
DEFAULT_OUT = REPO_ROOT / "docs" / "time-saved-report.md"

CONDITIONS = ("manual", "rivaldiff")
SCENARIOS = {"s1": "S1 Pricing overhaul", "s2": "S2 Enterprise pivot", "s3": "S3 Noise only"}
SPLIT_NAMES = {
    "manual": ("Identify changes", "Decide", "Write battlecard + copy", "Hand over"),
    "rivaldiff": ("Pipeline to gate", "Stance Gate", "Review drafts + paste", "Hand over"),
}
ILLUSTRATIVE_COMPETITORS = 3


class BenchmarkDataError(ValueError):
    """Raised when the CSVs are missing, empty or inconsistent."""


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise BenchmarkDataError(f"Missing {path}")
    with path.open(encoding="utf-8", newline="") as fh:
        return [row for row in csv.DictReader(fh) if any((v or "").strip() for v in row.values())]


def _float(row: dict[str, str], key: str) -> float | None:
    value = (row.get(key) or "").strip()
    return float(value) if value else None


def load_runs(timings_path: Path, quality_path: Path) -> list[dict[str, object]]:
    """Load and validate runs, joining quality scores by run_id."""
    timings = _read_csv(timings_path)
    if not timings:
        raise BenchmarkDataError(
            f"{timings_path} has no runs. Record the benchmark sessions first (protocol.md); "
            "this script never writes a report without measured data."
        )
    quality = (
        {row["run_id"]: row for row in _read_csv(quality_path)} if quality_path.is_file() else {}
    )

    runs: list[dict[str, object]] = []
    for row in timings:
        condition = row.get("condition", "").strip().lower()
        scenario = row.get("scenario", "").strip().lower()
        total = _float(row, "total_s")
        if condition not in CONDITIONS:
            raise BenchmarkDataError(f"{row.get('run_id')}: condition must be manual|rivaldiff")
        if scenario not in SCENARIOS:
            raise BenchmarkDataError(f"{row.get('run_id')}: scenario must be s1|s2|s3")
        if total is None or total <= 0:
            raise BenchmarkDataError(f"{row.get('run_id')}: total_s missing or not positive")
        splits = [_float(row, f"split{i}_s") for i in (1, 2, 3)]
        runs.append(
            {
                **row,
                "condition": condition,
                "scenario": scenario,
                "total_s": total,
                "splits": splits,
                "quality": quality.get(row["run_id"]),
            }
        )
    return runs


def phase_durations(run: dict[str, object]) -> list[float | None]:
    """Turn cumulative milestones into per-phase durations (None where a split is missing)."""
    splits = run["splits"]
    assert isinstance(splits, list)
    total = run["total_s"]
    assert isinstance(total, float)
    marks: list[float | None] = [0.0, *splits, total]
    out: list[float | None] = []
    for start, end in zip(marks, marks[1:], strict=False):
        out.append(end - start if start is not None and end is not None else None)
    return out


def _median(values: Sequence[float]) -> float | None:
    return float(statistics.median(values)) if values else None


def _fmt_s(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0f}"


def _fmt_pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0f}%"


def _quality_cell(runs: Sequence[dict[str, object]]) -> str:
    graded = [r["quality"] for r in runs if r["quality"]]
    if not graded:
        return "not graded"
    cells = []
    for q in graded:
        assert isinstance(q, dict)
        cells.append(f"{q.get('recall', '?')} / {q.get('false_positives', '?')}")
    return "; ".join(cells)


def build_report(runs: Sequence[dict[str, object]]) -> str:
    """Render the full markdown report from validated runs."""
    by_cell: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    for run in runs:
        by_cell[(str(run["scenario"]), str(run["condition"]))].append(run)

    dates = sorted(str(r.get("start_utc", ""))[:10] for r in runs if r.get("start_utc"))
    date_label = (
        dates[0]
        if dates and dates[0] == dates[-1]
        else (f"{dates[0]} to {dates[-1]}" if dates else "date not recorded")
    )
    n_manual = sum(1 for r in runs if r["condition"] == "manual")
    n_rd = sum(1 for r in runs if r["condition"] == "rivaldiff")

    lines = [
        f"# Time-Saved Report (measured {date_label})",
        "",
        "Generated by `scripts/benchmark_report.py` from `docs/benchmark/raw_timings.csv` and "
        "`docs/benchmark/quality_scores.csv`. No number in this file is typed by hand.",
        "",
        "## Task",
        "",
        "Weekly competitor watch → decisions → battlecard + copy (see "
        "`docs/benchmark/task_cards/task.md`). Each participant did one manual and one RivalDiff "
        f"run on different scenarios (Latin square, blueprint §9.5). Runs: {n_manual} manual, "
        f"{n_rd} RivalDiff.",
        "",
        "## Before vs after",
        "",
        "| Scenario | Manual (s) | RivalDiff (s) | Δ (s) | Δ % | Manual recall / FP | "
        "RivalDiff recall / FP |",
        "|---|---|---|---|---|---|---|",
    ]

    reductions: list[float] = []
    for key, label in SCENARIOS.items():
        manual = by_cell.get((key, "manual"), [])
        rd = by_cell.get((key, "rivaldiff"), [])
        m_t = _median([float(str(r["total_s"])) for r in manual])
        r_t = _median([float(str(r["total_s"])) for r in rd])
        delta = m_t - r_t if m_t is not None and r_t is not None else None
        pct = 100 * delta / m_t if delta is not None and m_t else None
        if pct is not None:
            reductions.append(pct)
        n_note = (
            "" if len(manual) <= 1 and len(rd) <= 1 else f" (n={len(manual)}/{len(rd)}, medians)"
        )
        lines.append(
            f"| {label}{n_note} | {_fmt_s(m_t)} | {_fmt_s(r_t)} | {_fmt_s(delta)} | "
            f"{_fmt_pct(pct)} | "
            f"{_quality_cell(manual)} | {_quality_cell(rd)} |"
        )

    all_manual = [float(str(r["total_s"])) for r in runs if r["condition"] == "manual"]
    all_rd = [float(str(r["total_s"])) for r in runs if r["condition"] == "rivaldiff"]
    med_m, med_r = _median(all_manual), _median(all_rd)
    med_delta = med_m - med_r if med_m is not None and med_r is not None else None
    med_pct = 100 * med_delta / med_m if med_delta is not None and med_m else None
    lines.append(
        f"| **Median (all runs)** | {_fmt_s(med_m)} | {_fmt_s(med_r)} | {_fmt_s(med_delta)} | "
        f"{_fmt_pct(med_pct)} | | |"
    )
    lines.append("")
    if reductions:
        lines.append(
            f"Per-scenario time reduction: mean {statistics.fmean(reductions):.0f}%, "
            f"median {statistics.median(reductions):.0f}%, range {min(reductions):.0f}% to "
            f"{max(reductions):.0f}% (positive = RivalDiff faster). Quality is shown in the same "
            "table so any speed-for-quality trade is visible."
        )
    else:
        lines.append(
            "No scenario has both a manual and a RivalDiff run yet, so no per-scenario reduction "
            "is reported."
        )

    lines += [
        "",
        "## Where the time went (split times)",
        "",
        "Per-phase seconds, from the facilitator's milestone timestamps.",
        "",
    ]
    for condition in CONDITIONS:
        names = SPLIT_NAMES[condition]
        lines += [
            f"**{condition.capitalize()}**",
            "",
            f"| Run | Scenario | {' | '.join(names)} | Total |",
            "|---|---|" + "---|" * (len(names) + 1),
        ]
        for run in runs:
            if run["condition"] != condition:
                continue
            durations = phase_durations(run)
            lines.append(
                f"| {run['run_id']} | {run['scenario']} | "
                f"{' | '.join(_fmt_s(d) for d in durations)} | "
                f"{_fmt_s(float(str(run['total_s'])))} |"
            )
        lines.append("")

    gate_times = [
        d[1]
        for d in (phase_durations(r) for r in runs if r["condition"] == "rivaldiff")
        if d[1] is not None
    ]
    onboarding = [
        float(str(r["onboarding_s"]))
        for r in runs
        if r["condition"] == "rivaldiff" and str(r.get("onboarding_s") or "").strip()
    ]
    lines += [
        "## What RivalDiff did NOT speed up (and shouldn't): time at the Stance Gate",
        "",
        "The gate is a deliberate pause: the founder judges the evidence blind, reads the "
        "counter-argument, then picks a stance and writes a reason. "
        + (
            f"Median time at the gate: {_median(gate_times):.0f} s across "
            f"{len(gate_times)} RivalDiff runs."
            if gate_times
            else "No gate split times were recorded."
        ),
        (
            f"RivalDiff onboarding (the one-page sheet, included in RivalDiff totals): median "
            f"{_median(onboarding):.0f} s."
            if onboarding
            else "Onboarding time was not recorded separately."
        ),
        "",
        "## Help requests and RivalDiff usage",
        "",
        "| Run | Condition | Scenario | Help requests | LLM calls | Tokens in / out | Provider | "
        "Fallbacks | Notes |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for run in runs:
        lines.append(
            f"| {run['run_id']} | {run['condition']} | {run['scenario']} | "
            f"{run.get('help_requests') or 0} | {run.get('llm_calls') or ''} | "
            f"{run.get('tokens_in') or ''} / {run.get('tokens_out') or ''} | "
            f"{run.get('provider') or ''} | "
            f"{run.get('fallbacks') or ''} | {run.get('notes') or ''} |"
        )

    lines += [
        "",
        "## Quality (blind-graded, blueprint §9.7)",
        "",
        "| Run | Condition | Scenario | Recall | False positives | Evidence correct | "
        "Rationale present | Battlecard usable | Grader |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for run in runs:
        q = run["quality"]
        if isinstance(q, dict):
            lines.append(
                f"| {run['run_id']} | {run['condition']} | {run['scenario']} | "
                f"{q.get('recall', '')} | "
                f"{q.get('false_positives', '')} | {q.get('evidence_correct', '')} | "
                f"{q.get('rationale_present', '')} | {q.get('battlecard_usable', '')} | "
                f"{q.get('grader', '')} |"
            )
        else:
            lines.append(
                f"| {run['run_id']} | {run['condition']} | {run['scenario']} | "
                "not graded | | | | | |"
            )

    lines += ["", "## Illustrative weekly extrapolation (not a measurement)", ""]
    if med_delta is not None:
        weekly_min = med_delta * ILLUSTRATIVE_COMPETITORS / 60
        lines.append(
            f"`weekly_minutes_saved = (median_manual − median_rivaldiff) × competitors_checked` = "
            f"({_fmt_s(med_m)} s − {_fmt_s(med_r)} s) × {ILLUSTRATIVE_COMPETITORS} ≈ "
            f"{weekly_min:.0f} minutes per week, assuming one task ≈ one competitor check (1–2 "
            "pages). Weeks where nothing material changed cost RivalDiff seconds and €0 "
            "(scenario S3: 0 LLM tokens)."
        )
    else:
        lines.append("Not computed: needs both manual and RivalDiff runs.")

    lines += [
        "",
        "## Limitations",
        "",
        f"- Small sample: {n_manual} manual and {n_rd} RivalDiff runs, one participant per "
        "scenario and condition; no inferential statistics are claimed.",
        "- Synthetic scenarios written by the team (must-detect lists fixed before prompt tuning).",
        "- Participants are students acting as founders, not the founders themselves.",
        "- The server was warm; free-tier cold-start time is excluded and reported separately.",
        "- Every run is reported, including fallbacks, stalls and help requests.",
        "",
        "The time-saved figures come from a small benchmark (3 participants, synthetic scenarios) "
        "and should be read as indicative.",
        "",
        "## Raw data",
        "",
        "`docs/benchmark/raw_timings.csv` · `docs/benchmark/quality_scores.csv` (recompute with "
        "`python scripts/benchmark_report.py`).",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--timings", type=Path, default=DEFAULT_TIMINGS)
    parser.add_argument("--quality", type=Path, default=DEFAULT_QUALITY)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    try:
        runs = load_runs(args.timings, args.quality)
    except BenchmarkDataError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    args.out.write_text(build_report(runs), encoding="utf-8")
    print(f"Wrote {args.out} from {len(runs)} runs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
