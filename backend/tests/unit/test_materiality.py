"""Unit tests for deterministic alignment, number normalization, and materiality scoring."""

from __future__ import annotations

from decimal import Decimal

import pytest
from rapidfuzz import fuzz

from app.diff.align import RawChange, align_with_stats
from app.diff.materiality import (
    MATERIALITY_THRESHOLD,
    extract_keywords,
    extract_normalized_numbers,
    load_commercial_keywords,
    score_change,
    score_texts,
)
from app.ingest.extractor import Block, BlockKind


def _block(
    block_id: str,
    kind: BlockKind,
    text: str,
    key: str | None = None,
    url: str = "https://example.com/",
    section_path: list[str] | None = None,
) -> Block:
    return Block(
        block_id=block_id,
        url=url,
        section_path=section_path or [],
        kind=kind,
        text=text,
        key=(key if key is not None else text.casefold()),
    )


def test_numbers_equivalence() -> None:
    assert extract_normalized_numbers("Trusted by 3,000+ teams") == {Decimal("3000"): 1}
    assert extract_normalized_numbers("Trusted by 3.000+ teams") == {Decimal("3000"): 1}
    assert extract_normalized_numbers("Trusted by 3 000+ teams") == {Decimal("3000"): 1}
    assert extract_normalized_numbers("Trusted by 3000+ teams") == {Decimal("3000"): 1}

    assert extract_normalized_numbers("€8 per user / month") != extract_normalized_numbers(
        "€10 per user / month"
    )
    assert extract_normalized_numbers("Annual (save 20%)") != extract_normalized_numbers(
        "Annual (save 25%)"
    )

    # Masked volatile tokens (dates, times, copyright years) are excluded when mask_first=True.
    assert extract_normalized_numbers("Released Nov 30, 2026 for €49") == {Decimal("49"): 1}
    assert extract_normalized_numbers("Updated 09:42 UTC") == {}
    assert extract_normalized_numbers("© 2026 Pulsegrid Ltd") == {}


def test_lexicon_and_brand_exclusion() -> None:
    keywords = load_commercial_keywords()
    assert "enterprise" in keywords
    assert "soc 2" in keywords
    assert "small teams" in keywords

    # Integration nouns must never trigger commercial keyword deltas (§7.4).
    assert extract_keywords("Integrations: Slack, Microsoft Teams, Google Chat") == set()
    assert extract_keywords("SOC 2 Type II certified") == {"soc 2"}


def test_blueprint_worked_example_1_price_rise() -> None:
    before = "€8 per user / month"
    after = "€10 per user / month"
    sim = fuzz.ratio(before.casefold(), after.casefold()) / 100.0
    res = score_texts("price", "modified", before, after, similarity=sim)
    assert res.numeric_delta is True
    assert res.keyword_delta is False
    assert res.score >= MATERIALITY_THRESHOLD
    assert res.material is True


def test_blueprint_worked_example_2_annual_discount() -> None:
    before = "Annual (save 20%)"
    after = "Annual (save 25%)"
    sim = fuzz.ratio(before.casefold(), after.casefold()) / 100.0
    res = score_texts("paragraph", "modified", before, after, similarity=sim)
    assert res.numeric_delta is True
    assert res.keyword_delta is False
    assert res.score >= MATERIALITY_THRESHOLD
    assert res.material is True


def test_blueprint_worked_example_3_cta_minor_tweak() -> None:
    before = "Get started free"
    after = "Get started for free"
    sim = fuzz.ratio(before.casefold(), after.casefold()) / 100.0
    res = score_texts("cta", "modified", before, after, similarity=sim)
    assert res.numeric_delta is False
    assert res.keyword_delta is False
    assert round(res.score, 2) == 0.08
    assert res.score == pytest.approx(0.08, abs=0.005)
    assert res.material is False


def test_blueprint_worked_example_4_heading_icp_pivot() -> None:
    before = "The async standup tool small teams love"
    after = "The async operations platform for enterprise teams"
    sim = fuzz.ratio(before.casefold(), after.casefold()) / 100.0
    res = score_texts("heading", "modified", before, after, similarity=sim)
    assert res.numeric_delta is False
    assert res.keyword_delta is True
    assert res.keywords_added == ["enterprise"]
    assert res.keywords_removed == ["small teams"]
    assert res.score >= MATERIALITY_THRESHOLD
    assert res.material is True


def test_blueprint_worked_example_5_added_soc2_bullet() -> None:
    res = score_texts("bullet", "added", "", "SOC 2 Type II certified")
    assert res.numeric_delta is True
    assert res.keyword_delta is True
    assert res.keywords_added == ["soc 2"]
    assert res.score == 1.50
    assert res.material is True


def test_blueprint_worked_example_6_added_plain_paragraph() -> None:
    res = score_texts(
        "paragraph",
        "added",
        "",
        "Teams collaborate asynchronously across offices and departments.",
    )
    assert res.numeric_delta is False
    assert res.keyword_delta is False
    assert res.score == 0.35
    assert res.material is False


def test_blueprint_worked_example_7_copyright_suppressed_by_alignment() -> None:
    b_before = _block("b0", "paragraph", "© 2025 Pulsegrid", key="©year pulsegrid")
    b_after = _block("a0", "paragraph", "© 2026 Pulsegrid", key="©year pulsegrid")
    changes, reorder_count, equal_pairs = align_with_stats([b_before], [b_after])
    assert changes == []
    assert reorder_count == 0
    assert equal_pairs == [(b_before, b_after)]


def test_small_edit_cutoff_blocks_non_semantic_price_edit() -> None:
    # Magnitude < 0.08 with no numeric/keyword delta must not be material even if w * m < 0.45.
    change = RawChange(
        op="modified",
        before=_block("b0", "price", "Custom pricing for teams"),
        after=_block("a0", "price", "Custom pricing for team"),
        similarity=0.96,
    )
    res = score_change(change)
    assert res.numeric_delta is False
    assert res.keyword_delta is False
    assert res.material is False


def test_align_drop_moves_and_same_kind_pairing() -> None:
    before = [
        _block("b0", "heading", "Alpha", key="alpha"),
        _block("b1", "bullet", "Slack check-ins", key="slack check-ins"),
        _block("b2", "bullet", "Weekly digest", key="weekly digest"),
    ]
    after = [
        _block("a0", "bullet", "Weekly digest", key="weekly digest"),
        _block("a1", "heading", "Alpha", key="alpha"),
        _block("a2", "bullet", "Slack check-ins", key="slack check-ins"),
    ]
    changes, reorder_count, _ = align_with_stats(before, after)
    assert changes == []
    assert reorder_count == 1
