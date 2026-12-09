"""Tests preventing drift between frugal prompt schema sketches and Pydantic models."""

from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from app.llm.prompts import CLASSIFY_SCHEMA_SKETCH, SYNTHESIZE_SCHEMA_SKETCH
from app.llm.schemas import (
    BattlecardEntryLLM,
    ClassificationOutput,
    CopySuggestionLLM,
    CounterInterpretation,
    SignalDecisionIn,
    SignalLLM,
    Stance,
    SynthesisOutput,
    Verdict,
)


def _extract_quoted_keys(sketch: str) -> set[str]:
    return set(re.findall(r'"([a-z_]+)"\s*:', sketch))


def test_classify_schema_sketch_matches_pydantic_fields() -> None:
    sketch_keys = _extract_quoted_keys(CLASSIFY_SCHEMA_SKETCH)
    expected_keys = (
        set(ClassificationOutput.model_fields.keys())
        | set(SignalLLM.model_fields.keys())
        | set(CounterInterpretation.model_fields.keys())
    )
    assert sketch_keys == expected_keys


def test_synthesize_schema_sketch_matches_pydantic_fields() -> None:
    sketch_keys = _extract_quoted_keys(SYNTHESIZE_SCHEMA_SKETCH)
    expected_keys = (
        set(SynthesisOutput.model_fields.keys())
        | set(BattlecardEntryLLM.model_fields.keys())
        | set(CopySuggestionLLM.model_fields.keys())
    )
    assert sketch_keys == expected_keys


def test_signal_decision_in_rules() -> None:
    valid = SignalDecisionIn(
        verdict=Verdict.material_threat,
        stance=Stance.counter_position,
        rationale="Agencies hate per-seat creep so our flat €49 plan wins.",
        time_on_signal_ms=4200,
    )
    assert valid.stance == Stance.counter_position

    with pytest.raises(ValidationError, match="stance is required"):
        SignalDecisionIn(
            verdict=Verdict.material_threat,
            stance=None,
            rationale="Agencies hate per-seat creep so our flat €49 plan wins.",
            time_on_signal_ms=1000,
        )

    with pytest.raises(ValidationError, match="stance is only allowed"):
        SignalDecisionIn(
            verdict=Verdict.ignore_noise,
            stance=Stance.ignore,
            rationale="This change only hits 3-user hobbyists outside our target ICP.",
            time_on_signal_ms=1000,
        )

    with pytest.raises(ValidationError):
        SignalDecisionIn(
            verdict=Verdict.ignore_noise,
            stance=None,
            rationale="looks good",
            time_on_signal_ms=1000,
        )

    with pytest.raises(ValidationError, match="one real sentence"):
        SignalDecisionIn(
            verdict=Verdict.ignore_noise,
            stance=None,
            rationale="supercalifragilisticexpialidocious",
            time_on_signal_ms=1000,
        )
