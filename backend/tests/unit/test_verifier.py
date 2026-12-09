"""Tests for deterministic citation verification, provenance overwrite, and evidence strength."""

from __future__ import annotations

from app.diff.engine import DiffChunk
from app.llm.schemas import (
    ChangeType,
    ClassificationOutput,
    CounterInterpretation,
    SignalLLM,
)
from app.llm.verifier import verify_classification, verify_quote


def _chunk(
    chunk_id: str,
    *,
    url: str = "https://checkwise.example/pricing",
    section: str = "Pricing > Team",
    op: str = "modified",
    before_text: str = "Team — €8 per user / month",
    after_text: str = "Team — €10 per user / month",
    score: float = 0.68,
) -> DiffChunk:
    return DiffChunk(
        chunk_id=chunk_id,
        url=url,
        section_label=section,
        kind="price",
        op=op,  # type: ignore[arg-type]
        before_text=before_text,
        after_text=after_text,
        score=score,
        numeric_delta=True,
        keyword_delta=False,
        keywords_added=[],
        keywords_removed=[],
        material=True,
    )


def _signal(
    *,
    chunk_ids: list[str],
    quote_chunk_id: str,
    before_quote: str,
    after_quote: str,
    source_url: str = "https://checkwise.example/pricing",
    section_label: str = "Pricing > Team",
    confidence_score: float = 0.78,
) -> SignalLLM:
    return SignalLLM(
        chunk_ids=chunk_ids,
        quote_chunk_id=quote_chunk_id,
        change_type=ChangeType.pricing_shift,
        severity_estimate="high",
        headline="Team price increased from €8 to €10 per user",
        before_quote=before_quote,
        after_quote=after_quote,
        source_url=source_url,
        section_label=section_label,
        reasoning="The competitor raised per-seat monthly Team pricing by 25 percent.",
        confidence_score=confidence_score,
        counter_interpretation=CounterInterpretation(
            why_you_might_ignore_this=(
                "Could be a localized or A/B pricing test while annual discounts rise."
            ),
            alternative_explanation="ab_test",
            evidence_that_would_confirm="Check the annual billing toggle again in 7 days.",
        ),
    )


def test_verify_quote_exact_normalized_empty_and_paraphrase() -> None:
    assert (
        verify_quote("€8 per user", "Team — €8 per user / month", "modified", "before")
        == "verified_exact"
    )
    assert (
        verify_quote(
            "Team - €8   per user",
            "Team — €8 per user / month",
            "modified",
            "before",
        )
        == "verified_normalized"
    )
    assert verify_quote("", "", "added", "before") == "empty_ok"
    assert verify_quote("", "Team — €8", "modified", "before") == "unverified"
    assert (
        verify_quote(
            "Team plan costs eight euros monthly",
            "Team — €8 per user / month",
            "modified",
            "before",
        )
        == "unverified"
    )


def test_verify_classification_provenance_overwrite_and_corroboration() -> None:
    c1 = _chunk("c01", url="https://cadenzahq.example/", section="Hero", score=0.8)
    c2 = _chunk(
        "c02",
        url="https://cadenzahq.example/pricing",
        section="Pricing > Pro",
        before_text="€6 per user / month",
        after_text="€9 per user / month",
        score=0.9,
    )
    c3 = _chunk(
        "c03", section="FAQ", op="added", before_text="", after_text="No free plan", score=0.7
    )

    sig = _signal(
        chunk_ids=["c01", "c02"],
        quote_chunk_id="c02",
        before_quote="€6 per user / month",
        after_quote="€9 per user / month",
        source_url="https://wrong-hallucinated.example/fake",
        section_label="Invented Section",
        confidence_score=0.85,
    )
    out = ClassificationOutput(signals=[sig], unclassified_chunk_ids=[])
    res = verify_classification(out, [c1, c2, c3])

    assert len(res.signals) == 1
    enriched = res.signals[0]
    assert enriched.grounded is True
    assert enriched.source_url == "https://cadenzahq.example/pricing"
    assert enriched.section_label == "Pricing > Pro"
    assert enriched.evidence_strength == 0.97
    assert enriched.evidence_label == "strong"
    assert enriched.overconfident is False
    assert len(res.provenance_corrections) == 1
    assert res.uncovered_chunk_ids == ["c03"]


def test_verify_classification_rejects_unknown_and_dedups_and_flags_overconfident() -> None:
    c1 = _chunk("c01", score=0.5)
    c2 = _chunk("c02", score=0.5)

    bad_unknown = _signal(
        chunk_ids=["c99"],
        quote_chunk_id="c99",
        before_quote="x",
        after_quote="y",
    )
    first = _signal(
        chunk_ids=["c01"],
        quote_chunk_id="c01",
        before_quote="paraphrased quote not in chunk",
        after_quote="Team — €10 per user / month",
        confidence_score=0.9,
    )
    duplicate = _signal(
        chunk_ids=["c01", "c02"],
        quote_chunk_id="c02",
        before_quote="Team — €8 per user / month",
        after_quote="Team — €10 per user / month",
    )

    out = ClassificationOutput(signals=[bad_unknown, first, duplicate])
    res = verify_classification(out, [c1, c2])

    assert res.rejected_signals_count == 1
    assert res.duplicate_chunk_ids == ["c01"]
    assert len(res.signals) == 2
    assert res.signals[0].grounded is False
    assert res.signals[0].before_verification == "unverified"
    assert res.signals[0].evidence_label == "weak"
    assert res.signals[0].overconfident is True
    assert res.signals[1].llm.chunk_ids == ["c02"]
