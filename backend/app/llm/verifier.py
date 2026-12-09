"""Deterministic citation verifier, provenance overwrite, and evidence strength scoring."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from app.diff.engine import DiffChunk
from app.diff.normalize import normalize
from app.llm.schemas import (
    ClassificationOutput,
    ClassificationResult,
    EnrichedSignal,
    EvidenceLabel,
    ProvenanceCorrection,
    SignalLLM,
    VerificationStatus,
)

OVERCONFIDENCE_GAP = 0.35


def verify_quote(
    quote: str,
    side_text: str,
    op: str,
    side: Literal["before", "after"],
) -> VerificationStatus:
    """Verify a quote against source diff text without fuzzy matching."""
    if quote == "":
        expected_empty = (side == "before" and op == "added") or (
            side == "after" and op == "removed"
        )
        return "empty_ok" if expected_empty else "unverified"
    if quote in side_text:
        return "verified_exact"
    if normalize(quote).casefold() in normalize(side_text).casefold():
        return "verified_normalized"
    return "unverified"


def compute_evidence_strength(
    grounded: bool,
    chunks: Sequence[DiffChunk],
) -> tuple[float, EvidenceLabel]:
    """Compute deterministic 0..1 evidence strength score and categorical label."""
    if not chunks:
        return 0.0, "weak"
    max_score = max(c.score for c in chunks)
    corroborated = len({c.section_label for c in chunks}) >= 2 or len({c.url for c in chunks}) >= 2
    score = round(
        0.5 * (1.0 if grounded else 0.0)
        + 0.3 * min(1.0, max_score)
        + 0.2 * (1.0 if corroborated else 0.0),
        4,
    )
    if score >= 0.75:
        label: EvidenceLabel = "strong"
    elif score >= 0.45:
        label = "moderate"
    else:
        label = "weak"
    return score, label


def enrich_signal(
    sig: SignalLLM,
    chunks_by_id: dict[str, DiffChunk],
    *,
    signal_id: str,
) -> tuple[EnrichedSignal, ProvenanceCorrection | None]:
    """Verify quotes, overwrite provenance from chunk, and score evidence strength."""
    qc = chunks_by_id[sig.quote_chunk_id]
    bv = verify_quote(sig.before_quote, qc.before_text, qc.op, "before")
    av = verify_quote(sig.after_quote, qc.after_text, qc.op, "after")
    grounded = bv != "unverified" and av != "unverified"

    cited_chunks = [chunks_by_id[cid] for cid in sig.chunk_ids]
    strength, label = compute_evidence_strength(grounded, cited_chunks)
    overconfident = (sig.confidence_score - strength) > OVERCONFIDENCE_GAP

    correction: ProvenanceCorrection | None = None
    if sig.source_url != qc.url or sig.section_label != qc.section_label:
        correction = ProvenanceCorrection(
            signal_id=signal_id,
            quote_chunk_id=sig.quote_chunk_id,
            llm_source_url=sig.source_url,
            actual_source_url=qc.url,
            llm_section_label=sig.section_label,
            actual_section_label=qc.section_label,
        )

    enriched = EnrichedSignal(
        signal_id=signal_id,
        llm=sig,
        source_url=qc.url,
        section_label=qc.section_label,
        before_verification=bv,
        after_verification=av,
        grounded=grounded,
        evidence_strength=strength,
        evidence_label=label,
        overconfident=overconfident,
    )
    return enriched, correction


def verify_classification(
    output: ClassificationOutput,
    material_chunks: Sequence[DiffChunk],
) -> ClassificationResult:
    """Validate chunk references, enforce 1-signal-per-chunk, and verify all quotes."""
    chunks_by_id = {c.chunk_id: c for c in material_chunks}
    claimed_chunks: set[str] = set()
    duplicate_chunk_ids: list[str] = []
    rejected_signals_count = 0
    enriched_signals: list[EnrichedSignal] = []
    provenance_corrections: list[ProvenanceCorrection] = []

    for raw_sig in output.signals:
        if raw_sig.quote_chunk_id not in chunks_by_id or any(
            cid not in chunks_by_id for cid in raw_sig.chunk_ids
        ):
            rejected_signals_count += 1
            continue

        if raw_sig.quote_chunk_id in claimed_chunks:
            duplicate_chunk_ids.append(raw_sig.quote_chunk_id)
            rejected_signals_count += 1
            continue

        deduped_chunk_ids: list[str] = []
        for cid in raw_sig.chunk_ids:
            if cid in claimed_chunks:
                duplicate_chunk_ids.append(cid)
            elif cid not in deduped_chunk_ids:
                deduped_chunk_ids.append(cid)

        if not deduped_chunk_ids:
            rejected_signals_count += 1
            continue

        for cid in deduped_chunk_ids:
            claimed_chunks.add(cid)

        cleaned_sig = raw_sig.model_copy(update={"chunk_ids": deduped_chunk_ids})
        signal_id = f"sig_{len(enriched_signals) + 1:02d}"
        enriched, correction = enrich_signal(cleaned_sig, chunks_by_id, signal_id=signal_id)
        enriched_signals.append(enriched)
        if correction is not None:
            provenance_corrections.append(correction)

    unclassified = [
        cid
        for cid in output.unclassified_chunk_ids
        if cid in chunks_by_id and cid not in claimed_chunks
    ]
    unclassified_set = set(unclassified)
    uncovered = [
        c.chunk_id
        for c in material_chunks
        if c.chunk_id not in claimed_chunks and c.chunk_id not in unclassified_set
    ]

    return ClassificationResult(
        signals=enriched_signals,
        unclassified_chunk_ids=unclassified,
        uncovered_chunk_ids=uncovered,
        rejected_signals_count=rejected_signals_count,
        duplicate_chunk_ids=duplicate_chunk_ids,
        provenance_corrections=provenance_corrections,
    )
