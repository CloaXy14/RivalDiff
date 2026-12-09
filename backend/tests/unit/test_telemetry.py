"""Tests for token estimation, prompt budget chunk packing, and frugality metrics."""

from __future__ import annotations

from app.core.telemetry import (
    RunTelemetry,
    compute_frugality,
    estimate_tokens,
    pack_chunks_for_classification,
)
from app.diff.engine import DiffChunk, run_diff
from app.ingest.demo_loader import DEFAULT_SCENARIOS_DIR, load_scenario, load_scenario_snapshots
from app.llm.providers.base import TokenUsage


def _make_chunk(idx: int, score: float) -> DiffChunk:
    return DiffChunk(
        chunk_id=f"c{idx:02d}",
        url="https://cadenzahq.example/pricing",
        section_label="Pricing > Workspace plans",
        kind="bullet",
        op="added",
        before_text="",
        after_text=f"Enterprise capability number {idx} with SLA and audit trails.",
        score=score,
        numeric_delta=False,
        keyword_delta=True,
        keywords_added=["sla"],
        keywords_removed=[],
        material=True,
    )


def test_estimate_tokens_and_pack_32_chunks() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("hello world") > 0

    chunks = [_make_chunk(i, score=0.5 + (i % 5) * 0.2) for i in range(1, 33)]
    included, overflow = pack_chunks_for_classification(chunks, base_prompt_tokens=900)
    assert len(included) == 24
    assert len(overflow) == 8
    assert min(c.score for c in included) >= max(c.score for c in overflow)


def test_compute_frugality_s1_and_s3_short_circuit() -> None:
    s3_pairs = load_scenario_snapshots("s3_noise_only")
    s3_scen = load_scenario("s3_noise_only")
    s3_raw = [
        (
            (DEFAULT_SCENARIOS_DIR / "s3_noise_only" / s3_scen.snapshots[u].t_minus_1).read_text(
                encoding="utf-8"
            ),
            (DEFAULT_SCENARIOS_DIR / "s3_noise_only" / s3_scen.snapshots[u].t0).read_text(
                encoding="utf-8"
            ),
        )
        for u in s3_scen.urls
    ]
    s3_diff = run_diff(s3_pairs)
    assert s3_diff.short_circuit is True

    metrics_s3 = compute_frugality(
        "system prompt",
        "Tallyflow positioning",
        s3_pairs,
        s3_raw,
        "",
        short_circuit=True,
    )
    assert metrics_s3.diff_prompt_tokens_est == 0
    assert metrics_s3.saved_pct_clean == 1.0
    assert metrics_s3.saved_pct_raw == 1.0
    assert metrics_s3.naive_tokens_raw_html > metrics_s3.naive_tokens_clean

    tel = RunTelemetry()
    tel.add_usage(TokenUsage(prompt_tokens=1500, completion_tokens=600), succeeded=True)
    assert tel.cost_eur == 0.0
    assert tel.successful_calls == 1
