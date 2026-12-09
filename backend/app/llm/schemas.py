"""Strict Pydantic v2 schemas for LLM Calls 1 & 2, gate decisions, and verification."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TokensSource = Literal["provider", "estimated", "recorded"]


class TokenUsage(BaseModel):
    """Token consumption and source attribution for a single provider response."""

    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    tokens_source: TokensSource = "provider"


class ChatMessage(BaseModel):
    """Role/content pair passed to LLM provider adapters."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant"]
    content: str


class ChangeType(StrEnum):
    pricing_shift = "pricing_shift"
    icp_pivot = "icp_pivot"
    feature_claim = "feature_claim"
    messaging_reframe = "messaging_reframe"
    packaging_change = "packaging_change"


Severity = Literal["low", "medium", "high"]
AltExplanation = Literal[
    "temporary_promotion",
    "ab_test",
    "regional_variation",
    "vanity_rewording",
    "beta_or_experiment",
    "different_icp",
    "error_or_typo",
    "other",
]


class CounterInterpretation(BaseModel):
    """Mandatory anti-panic counter-hypothesis required for every Call 1 signal."""

    model_config = ConfigDict(extra="forbid")

    why_you_might_ignore_this: Annotated[str, Field(min_length=30, max_length=400)]
    alternative_explanation: AltExplanation
    evidence_that_would_confirm: Annotated[str, Field(min_length=15, max_length=300)]


class SignalLLM(BaseModel):
    """Single competitor change signal produced by Call 1."""

    model_config = ConfigDict(extra="forbid")

    chunk_ids: Annotated[list[str], Field(min_length=1, max_length=8)]
    quote_chunk_id: str
    change_type: ChangeType
    severity_estimate: Severity
    headline: Annotated[str, Field(min_length=10, max_length=120)]
    before_quote: Annotated[str, Field(max_length=240)]
    after_quote: Annotated[str, Field(max_length=240)]
    source_url: str
    section_label: Annotated[str, Field(max_length=120)]
    reasoning: Annotated[str, Field(min_length=30, max_length=600)]
    confidence_score: Annotated[float, Field(ge=0.0, le=1.0)]
    counter_interpretation: CounterInterpretation

    @model_validator(mode="after")
    def _quote_chunk_cited(self) -> SignalLLM:
        if self.quote_chunk_id not in self.chunk_ids:
            raise ValueError("quote_chunk_id must be one of chunk_ids")
        if not self.before_quote and not self.after_quote:
            raise ValueError("at least one quote is required")
        return self


class ClassificationOutput(BaseModel):
    """Top-level Call 1 JSON schema enforced on LLM responses."""

    model_config = ConfigDict(extra="forbid")

    signals: Annotated[list[SignalLLM], Field(max_length=6)]
    unclassified_chunk_ids: list[str] = Field(default_factory=list)


class Stance(StrEnum):
    ignore = "ignore"
    match = "match"
    counter_position = "counter_position"
    double_down = "double_down"


class Verdict(StrEnum):
    material_threat = "material_threat"
    ignore_noise = "ignore_noise"
    needs_more_evidence = "needs_more_evidence"


GENERIC_RATIONALES: frozenset[str] = frozenset(
    {
        "ok",
        "agree",
        "fine",
        "yes",
        "no",
        "makes sense",
        "looks good",
        "as suggested",
        "same as ai",
    }
)


class SignalDecisionIn(BaseModel):
    """Founder gate decision for a single signal (Step C)."""

    model_config = ConfigDict(extra="forbid")

    verdict: Verdict
    stance: Stance | None = None
    rationale: Annotated[str, Field(min_length=20, max_length=280)]
    override_change_type: ChangeType | None = None
    override_severity: Severity | None = None
    manually_verified_quote: bool = False
    time_on_signal_ms: Annotated[int, Field(ge=0)]

    @model_validator(mode="after")
    def _rules(self) -> SignalDecisionIn:
        if self.verdict == Verdict.material_threat and self.stance is None:
            raise ValueError("A stance is required for a Material Threat")
        if self.verdict != Verdict.material_threat and self.stance is not None:
            raise ValueError("A stance is only allowed for a Material Threat")
        words = re.findall(r"\w+", self.rationale)
        if len(words) < 5 or self.rationale.strip().casefold() in GENERIC_RATIONALES:
            raise ValueError("Explain your reasoning in one real sentence (5+ words)")
        return self


CopyPlacement = Literal[
    "hero_headline",
    "hero_subheadline",
    "pricing_page",
    "comparison_page",
    "faq",
    "sales_email_snippet",
]


class BattlecardEntryLLM(BaseModel):
    """Stance-conditioned sales battlecard draft produced by Call 2."""

    model_config = ConfigDict(extra="forbid")

    signal_id: str
    competitor_move: Annotated[str, Field(min_length=10, max_length=200)]
    stance_applied: Stance
    talk_track: Annotated[
        list[Annotated[str, Field(max_length=220)]],
        Field(min_length=2, max_length=4),
    ]
    likely_objection: Annotated[str, Field(max_length=200)]
    objection_response: Annotated[str, Field(max_length=300)]
    stance_risk: Annotated[str, Field(min_length=10, max_length=200)]


class CopySuggestionLLM(BaseModel):
    """Stance-conditioned website/sales copy draft produced by Call 2."""

    model_config = ConfigDict(extra="forbid")

    signal_id: str
    placement: CopyPlacement
    draft_text: Annotated[str, Field(min_length=10, max_length=160)]
    why_this_supports_stance: Annotated[str, Field(max_length=200)]


class SynthesisOutput(BaseModel):
    """Top-level Call 2 JSON schema enforced on LLM responses."""

    model_config = ConfigDict(extra="forbid")

    battlecard: list[BattlecardEntryLLM]
    copy_suggestions: Annotated[list[CopySuggestionLLM], Field(max_length=12)]
    founder_to_confirm: Annotated[
        list[Annotated[str, Field(max_length=200)]],
        Field(max_length=8),
    ]


class FounderPositioning(BaseModel):
    """Founder product positioning passed into Calls 1 & 2."""

    model_config = ConfigDict(extra="forbid")

    product_name: Annotated[str, Field(min_length=1, max_length=120)]
    positioning: Annotated[str, Field(min_length=10, max_length=600)]
    icp: Annotated[str, Field(min_length=3, max_length=200)]
    key_differentiator: Annotated[str, Field(min_length=3, max_length=200)]


VerificationStatus = Literal["verified_exact", "verified_normalized", "empty_ok", "unverified"]
EvidenceLabel = Literal["strong", "moderate", "weak"]


class ProvenanceCorrection(BaseModel):
    """Recorded whenever LLM-supplied source_url or section_label diverges from DiffChunk."""

    model_config = ConfigDict(extra="forbid")

    signal_id: str
    quote_chunk_id: str
    llm_source_url: str
    actual_source_url: str
    llm_section_label: str
    actual_section_label: str


class EnrichedSignal(BaseModel):
    """Call 1 signal after deterministic verification and provenance overwrite."""

    model_config = ConfigDict(extra="forbid")

    signal_id: str
    llm: SignalLLM
    source_url: str
    section_label: str
    before_verification: VerificationStatus
    after_verification: VerificationStatus
    grounded: bool
    evidence_strength: float = Field(ge=0.0, le=1.0)
    evidence_label: EvidenceLabel
    overconfident: bool


class ClassificationResult(BaseModel):
    """Verified classification output + deterministic coverage diagnostics."""

    model_config = ConfigDict(extra="forbid")

    signals: list[EnrichedSignal]
    unclassified_chunk_ids: list[str]
    uncovered_chunk_ids: list[str]
    rejected_signals_count: int = 0
    duplicate_chunk_ids: list[str] = Field(default_factory=list)
    provenance_corrections: list[ProvenanceCorrection] = Field(default_factory=list)


class ApprovedSignalInput(BaseModel):
    """Founder-approved threat sent into Call 2 / template fallback."""

    model_config = ConfigDict(extra="forbid")

    signal_id: str
    headline: str
    effective_change_type: ChangeType
    effective_severity: Severity
    before_quote: str
    after_quote: str
    source_url: str
    section_label: str
    verification: tuple[VerificationStatus, VerificationStatus]
    stance: Stance
    rationale: str


class DraftFlag(BaseModel):
    """Deterministic warning attached to a Call 2 draft."""

    model_config = ConfigDict(extra="forbid")

    code: Literal["unsupported_number", "comparative_claim", "unverifiable_superlative"]
    detail: str


class VerifiedCitation(BaseModel):
    """Deterministic provenance block attached server-side to battlecard entries."""

    model_config = ConfigDict(extra="forbid")

    before_quote: str
    after_quote: str
    source_url: str
    section_label: str
    before_verification: VerificationStatus
    after_verification: VerificationStatus


class SynthesizedBattlecardEntry(BaseModel):
    """Complete battlecard draft with deterministic provenance and founder decision echo."""

    model_config = ConfigDict(extra="forbid")

    entry: BattlecardEntryLLM
    verified_citation: VerifiedCitation
    founder_verdict: Verdict = Verdict.material_threat
    founder_stance: Stance
    founder_rationale: str
    flags: list[DraftFlag] = Field(default_factory=list)
    label: str = "DRAFT — requires founder review"
    review_status: Literal["pending", "accepted", "edited", "rejected"] = "pending"
    generator: Literal["llm", "template_fallback"] = "llm"


class SynthesizedCopySuggestion(BaseModel):
    """Complete copy draft with deterministic flags and review state."""

    model_config = ConfigDict(extra="forbid")

    suggestion: CopySuggestionLLM
    flags: list[DraftFlag] = Field(default_factory=list)
    label: str = "DRAFT — requires founder review"
    review_status: Literal["pending", "accepted", "edited", "rejected"] = "pending"
    generator: Literal["llm", "template_fallback"] = "llm"


class SynthesisValidationResult(BaseModel):
    """Deterministic post-validation report for Call 2 outputs."""

    model_config = ConfigDict(extra="forbid")

    battlecard: list[SynthesizedBattlecardEntry]
    copy_suggestions: list[SynthesizedCopySuggestion]
    founder_to_confirm: list[str]
    missing_signal_ids: list[str] = Field(default_factory=list)
    stance_mismatch_ids: list[str] = Field(default_factory=list)
    needs_repair: bool = False
