"""Deterministic post-validators for Call 2 synthesis outputs."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal
from typing import Literal

from app.diff.materiality import extract_normalized_numbers
from app.llm.schemas import (
    ApprovedSignalInput,
    BattlecardEntryLLM,
    CopySuggestionLLM,
    DraftFlag,
    FounderPositioning,
    SynthesisOutput,
    SynthesisValidationResult,
    SynthesizedBattlecardEntry,
    SynthesizedCopySuggestion,
    VerifiedCitation,
)

_PLACEHOLDER_RE = re.compile(r"\[FOUNDER TO CONFIRM:[^\]]*\]", re.IGNORECASE)
_SUPERLATIVE_RE = re.compile(r"\b(?:best|#1|number one|leading|only)\b", re.IGNORECASE)
_NUMBER_DISPLAY_RE = re.compile(r"\d+(?:[.,\s]\d{3})*(?:[.,]\d+)?%?")
_THOUSANDS_SEP_RE = re.compile(r"[.,\s](?=\d{3}(?!\d))")

MAX_COPY_PER_SIGNAL = 2


def _build_corpus_numbers(
    positioning: FounderPositioning,
    approved: Sequence[ApprovedSignalInput],
) -> set[Decimal]:
    corpus_parts = [
        positioning.product_name,
        positioning.positioning,
        positioning.icp,
        positioning.key_differentiator,
    ]
    for sig in approved:
        corpus_parts.extend([sig.headline, sig.before_quote, sig.after_quote, sig.rationale])
    corpus = "\n".join(corpus_parts)
    return set(extract_normalized_numbers(corpus, mask_first=True).keys())


def _find_unsupported_numbers(text: str, corpus_numbers: set[Decimal]) -> list[str]:
    cleaned = _PLACEHOLDER_RE.sub(" ", text)
    unsupported: list[str] = []
    seen: set[str] = set()
    for match in _NUMBER_DISPLAY_RE.finditer(cleaned):
        raw_token = match.group(0)
        numeric_part = raw_token.rstrip("%")
        without_thousands = _THOUSANDS_SEP_RE.sub("", numeric_part)
        canonical = without_thousands.replace(",", ".")
        try:
            val = Decimal(canonical).normalize()
        except Exception:
            continue
        if val not in corpus_numbers and raw_token not in seen:
            unsupported.append(raw_token)
            seen.add(raw_token)
    return unsupported


def _flag_text(
    text: str,
    *,
    corpus_numbers: set[Decimal],
    competitor_name: str,
    check_comparative: bool,
) -> list[DraftFlag]:
    flags: list[DraftFlag] = []
    for num in _find_unsupported_numbers(text, corpus_numbers):
        flags.append(
            DraftFlag(
                code="unsupported_number",
                detail=(
                    f'Number "{num}" does not appear in positioning, rationales, or verified quotes'
                ),
            )
        )
    if check_comparative and competitor_name.strip():
        comp_re = re.compile(r"\b" + re.escape(competitor_name.strip()) + r"\b", re.IGNORECASE)
        if comp_re.search(text):
            flags.append(
                DraftFlag(
                    code="comparative_claim",
                    detail=(
                        "EU comparative-advertising rules require objective, verifiable "
                        "comparisons — check before publishing"
                    ),
                )
            )
    sup_match = _SUPERLATIVE_RE.search(text)
    if sup_match:
        flags.append(
            DraftFlag(
                code="unverifiable_superlative",
                detail=f'Contains unverifiable superlative "{sup_match.group(0)}"',
            )
        )
    return flags


def validate_synthesis(
    output: SynthesisOutput,
    approved: Sequence[ApprovedSignalInput],
    positioning: FounderPositioning,
    competitor_name: str,
    *,
    generator: Literal["llm", "template_fallback"] = "llm",
) -> SynthesisValidationResult:
    """Validate coverage, stance fidelity, numbers, comparative claims, and copy caps."""
    approved_by_id = {sig.signal_id: sig for sig in approved}
    corpus_numbers = _build_corpus_numbers(positioning, approved)

    seen_entry_ids: set[str] = set()
    missing_signal_ids: list[str] = []
    stance_mismatch_ids: list[str] = []

    validated_entries: list[SynthesizedBattlecardEntry] = []
    for entry in output.battlecard:
        sig = approved_by_id.get(entry.signal_id)
        if sig is None:
            continue
        seen_entry_ids.add(entry.signal_id)
        if entry.stance_applied != sig.stance:
            stance_mismatch_ids.append(entry.signal_id)

        combined_entry_text = "\n".join(
            [
                entry.competitor_move,
                *entry.talk_track,
                entry.likely_objection,
                entry.objection_response,
                entry.stance_risk,
            ]
        )
        entry_flags = _flag_text(
            combined_entry_text,
            corpus_numbers=corpus_numbers,
            competitor_name=competitor_name,
            check_comparative=False,
        )
        validated_entries.append(
            SynthesizedBattlecardEntry(
                entry=entry,
                verified_citation=VerifiedCitation(
                    before_quote=sig.before_quote,
                    after_quote=sig.after_quote,
                    source_url=sig.source_url,
                    section_label=sig.section_label,
                    before_verification=sig.verification[0],
                    after_verification=sig.verification[1],
                ),
                founder_stance=sig.stance,
                founder_rationale=sig.rationale,
                flags=entry_flags,
                generator=generator,
            )
        )

    for sig in approved:
        if sig.signal_id not in seen_entry_ids:
            missing_signal_ids.append(sig.signal_id)

    copy_counts: dict[str, int] = defaultdict(int)
    validated_copy: list[SynthesizedCopySuggestion] = []
    for suggestion in output.copy_suggestions:
        if suggestion.signal_id not in approved_by_id:
            continue
        if copy_counts[suggestion.signal_id] >= MAX_COPY_PER_SIGNAL:
            continue
        copy_counts[suggestion.signal_id] += 1

        copy_flags = _flag_text(
            f"{suggestion.draft_text}\n{suggestion.why_this_supports_stance}",
            corpus_numbers=corpus_numbers,
            competitor_name=competitor_name,
            check_comparative=True,
        )
        validated_copy.append(
            SynthesizedCopySuggestion(
                suggestion=suggestion,
                flags=copy_flags,
                generator=generator,
            )
        )

    return SynthesisValidationResult(
        battlecard=validated_entries,
        copy_suggestions=validated_copy,
        founder_to_confirm=list(output.founder_to_confirm),
        missing_signal_ids=missing_signal_ids,
        stance_mismatch_ids=stance_mismatch_ids,
        needs_repair=bool(missing_signal_ids or stance_mismatch_ids),
    )


def merge_missing_entries_with_fallback(
    primary: SynthesisOutput,
    fallback: SynthesisOutput,
    approved: Sequence[ApprovedSignalInput],
) -> SynthesisOutput:
    """Replace missing or stance-mismatched entries with deterministic template entries."""
    approved_by_id = {sig.signal_id: sig for sig in approved}
    good_entries: dict[str, BattlecardEntryLLM] = {}
    for entry in primary.battlecard:
        sig = approved_by_id.get(entry.signal_id)
        if sig is not None and entry.stance_applied == sig.stance:
            good_entries[entry.signal_id] = entry

    fallback_by_id = {e.signal_id: e for e in fallback.battlecard}
    merged_battlecard: list[BattlecardEntryLLM] = []
    for sig in approved:
        if sig.signal_id in good_entries:
            merged_battlecard.append(good_entries[sig.signal_id])
        elif sig.signal_id in fallback_by_id:
            merged_battlecard.append(fallback_by_id[sig.signal_id])

    merged_copy: list[CopySuggestionLLM] = list(primary.copy_suggestions)
    existing_copy_ids = {c.signal_id for c in merged_copy}
    for fb_copy in fallback.copy_suggestions:
        if fb_copy.signal_id not in existing_copy_ids and len(merged_copy) < 12:
            merged_copy.append(fb_copy)

    return SynthesisOutput(
        battlecard=merged_battlecard,
        copy_suggestions=merged_copy[:12],
        founder_to_confirm=primary.founder_to_confirm or fallback.founder_to_confirm,
    )
