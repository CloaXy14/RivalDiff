"""Phase 8 scripts: token measurement aggregation and benchmark report generation."""

from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.llm.schemas import SignalDecisionIn

SCRIPTS_DIR = Path(__file__).resolve().parents[3] / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


measure = _load("measure_runs")
report = _load("benchmark_report")


# --- measure_runs -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("scenario", "change_type"),
    [(s, c) for s, table in measure.CANONICAL.items() for c in table],
)
def test_canonical_decisions_pass_api_validation(scenario: str, change_type: str) -> None:
    signal = {"llm": {"change_type": change_type}, "grounded": True}
    SignalDecisionIn.model_validate(measure.canonical_decision(scenario, signal))


def test_ungrounded_threat_is_parked_not_auto_verified() -> None:
    payload = measure.canonical_decision(
        "s1_pricing_overhaul", {"llm": {"change_type": "feature_claim"}, "grounded": False}
    )
    assert payload["verdict"] == "needs_more_evidence"
    assert "stance" not in payload
    assert "manually_verified_quote" not in payload
    SignalDecisionIn.model_validate(payload)


def test_unknown_change_type_uses_default_decision() -> None:
    payload = measure.canonical_decision("s2", {"llm": {"change_type": "other"}, "grounded": True})
    assert payload["verdict"] == "needs_more_evidence"
    SignalDecisionIn.model_validate(payload)


def test_percentile_nearest_rank() -> None:
    assert measure.percentile([], 90) == 0.0
    assert measure.percentile([5], 90) == 5.0
    assert measure.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90) == 9.0


def _raw(run_id: str, scenario: str, **call: Any) -> dict[str, str]:
    base = {k: "" for k in measure.RAW_FIELDS}
    base.update(
        {"run_id": run_id, "scenario": scenario, "saved_pct_clean": "0.8", "saved_pct_raw": "0.95"}
    )
    base.update({k: str(v) for k, v in call.items()})
    return base


def test_aggregate_excludes_replays_and_flags_fallbacks() -> None:
    rows = [
        # Run A: call 1 fails on the first provider then succeeds; call 2 succeeds first try.
        _raw(
            "A",
            "s1",
            call_no=1,
            attempt=1,
            status="rate_limited",
            prompt_tokens=2000,
            latency_ms=100,
        ),
        _raw(
            "A",
            "s1",
            call_no=1,
            attempt=2,
            status="ok",
            prompt_tokens=2200,
            completion_tokens=700,
            latency_ms=900,
        ),
        _raw(
            "A",
            "s1",
            call_no=2,
            attempt=1,
            status="ok",
            prompt_tokens=1500,
            completion_tokens=1100,
            latency_ms=1200,
        ),
        # Run B: call 1 served only from the replay file (tokens must not count as spent).
        _raw("B", "s1", call_no=1, attempt=1, status="ok", replayed="True", prompt_tokens=2275),
        # Run C: S3 short-circuit, no LLM attempt at all.
        _raw("C", "s3", saved_pct_clean="1.0", saved_pct_raw="1.0"),
    ]
    stats = {(s["scenario"], s["call"]): s for s in measure.aggregate(rows)}

    call1 = stats[("s1", "call1")]
    assert call1["n"] == 2
    assert call1["fallback_rate"] == 1.0  # A needed 2 attempts, B never succeeded live
    assert call1["prompt_median"] == 2100.0  # median of 4200 (A, both attempts) and 0 (B)

    run_s1 = stats[("s1", "run")]
    assert run_s1["calls_per_run_mean"] == 1.5
    assert run_s1["saved_clean_median"] == 80.0
    assert run_s1["saved_raw_median"] == 95.0

    run_s3 = stats[("s3", "run")]
    assert run_s3["calls_per_run_mean"] == 0.0
    assert run_s3["fallback_rate"] == 0.0
    assert run_s3["saved_clean_median"] == 100.0
    assert ("s3", "call1") not in stats


def test_from_raw_regenerates_stats_and_markdown(tmp_path: Path) -> None:
    raw = tmp_path / "raw.csv"
    with raw.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=measure.RAW_FIELDS)
        writer.writeheader()
        writer.writerow(
            _raw(
                "A",
                "s1",
                measured_at="2026-12-16",
                git_sha="abc123",
                call_no=1,
                attempt=1,
                status="ok",
                provider="gemini_31_flash_lite",
                model="gemini-3.1-flash-lite",
                prompt_tokens=2275,
                completion_tokens=1107,
            )
        )
    stats_csv, md = tmp_path / "stats.csv", tmp_path / "gen.md"
    code = measure.main(
        ["--from-raw", "--raw-csv", str(raw), "--stats-csv", str(stats_csv), "--md", str(md)]
    )
    assert code == 0
    text = md.read_text(encoding="utf-8")
    assert "2026-12-16" in text and "abc123" in text
    assert "| s1 | call1 | 1 | 2275 / 2275 | 1107 / 1107 |" in text
    assert "gemini_31_flash_lite / gemini-3.1-flash-lite" in text
    assert stats_csv.read_text(encoding="utf-8").startswith(",".join(measure.STATS_FIELDS))


# --- benchmark_report -------------------------------------------------------------------

TIMING_HEADER = (
    "run_id,participant,condition,scenario,order,start_utc,end_utc,total_s,split1_s,split2_s,"
    "split3_s,onboarding_s,help_requests,tokens_in,tokens_out,llm_calls,provider,fallbacks,notes\n"
)
QUALITY_HEADER = (
    "run_id,recall,false_positives,evidence_correct,rationale_present,battlecard_usable,grader\n"
)


def _write_bench(tmp_path: Path, timing_rows: str, quality_rows: str = "") -> tuple[Path, Path]:
    timings, quality = tmp_path / "t.csv", tmp_path / "q.csv"
    timings.write_text(TIMING_HEADER + timing_rows, encoding="utf-8")
    quality.write_text(QUALITY_HEADER + quality_rows, encoding="utf-8")
    return timings, quality


def test_report_refuses_to_run_without_data(tmp_path: Path) -> None:
    timings, quality = _write_bench(tmp_path, "")
    out = tmp_path / "report.md"
    code = report.main(["--timings", str(timings), "--quality", str(quality), "--out", str(out)])
    assert code == 1
    assert not out.exists()


def test_report_rejects_invalid_condition(tmp_path: Path) -> None:
    timings, quality = _write_bench(
        tmp_path, "R1,P1,ai,s1,1,2026-12-15T09:00:00Z,,600,,,,,0,,,,,,\n"
    )
    with pytest.raises(report.BenchmarkDataError):
        report.load_runs(timings, quality)


def test_report_computes_deltas_from_csv(tmp_path: Path) -> None:
    timings, quality = _write_bench(
        tmp_path,
        "R1,P1,manual,s1,1,2026-12-15T09:00:00Z,,900,300,600,850,,0,,,,,,\n"
        "R2,P1,rivaldiff,s2,2,2026-12-15T09:30:00Z,,400,60,250,380,60,1,3000,1800,2,gemini,0,\n"
        "R3,P2,rivaldiff,s3,1,2026-12-15T10:00:00Z,,120,30,,,60,0,0,0,0,,0,short-circuit\n"
        "R4,P2,manual,s2,2,2026-12-15T10:20:00Z,,1200,500,800,1150,,0,,,,,,\n"
        "R5,P3,manual,s3,1,2026-12-15T11:00:00Z,,300,250,280,,,0,,,,,,\n"
        "R6,P3,rivaldiff,s1,2,2026-12-15T11:20:00Z,,450,70,300,430,60,0,2800,1700,2,gemini,1,\n",
        "R1,0.75,1,0.66,1,1,AB\nR6,1,0,1,1,1,AB\n",
    )
    text = report.build_report(report.load_runs(timings, quality))

    assert "# Time-Saved Report (measured 2026-12-15)" in text
    assert "| S1 Pricing overhaul | 900 | 450 | 450 | 50% | 0.75 / 1 | 1 / 0 |" in text
    assert "| S2 Enterprise pivot | 1200 | 400 | 800 | 67% | not graded | not graded |" in text
    assert "| S3 Noise only | 300 | 120 | 180 | 60% |" in text
    assert "| **Median (all runs)** | 900 | 400 | 500 | 56% | | |" in text
    # Gate time = split2 - split1 for RivalDiff runs with both splits (R2: 190, R6: 230).
    assert "Median time at the gate: 210 s across 2 RivalDiff runs." in text
    assert "| R3 | rivaldiff | s3 | 0 | 0 | 0 / 0 |  | 0 | short-circuit |" in text
    assert "should be read as indicative" in text


def test_phase_durations_handle_missing_splits() -> None:
    run: dict[str, object] = {"splits": [30.0, None, None], "total_s": 120.0}
    assert report.phase_durations(run) == [30.0, None, None, None]
