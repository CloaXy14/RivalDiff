"""Tests for Call 2 synthesis post-validators and 0-token template fallback."""

from __future__ import annotations

import pytest

from app.llm.schemas import (
    ApprovedSignalInput,
    BattlecardEntryLLM,
    ChangeType,
    CopySuggestionLLM,
    FounderPositioning,
    Stance,
    SynthesisOutput,
)
from app.llm.synthesis_validators import validate_synthesis
from app.llm.template_synth import synthesize_from_templates


def _positioning() -> FounderPositioning:
    return FounderPositioning(
        product_name="Tallyflow",
        positioning="Async Slack check-ins turned into client reports.",
        icp="Operations leads at remote agencies with 10-50 people.",
        key_differentiator="Flat agency pricing (€49/month up to 25 members, no per-seat fees).",
    )


def _approved(
    stance: Stance = Stance.counter_position, sig_id: str = "sig_01"
) -> ApprovedSignalInput:
    return ApprovedSignalInput(
        signal_id=sig_id,
        headline="Team price raised from €8 to €10 per user",
        effective_change_type=ChangeType.pricing_shift,
        effective_severity="high",
        before_quote="€8 per user / month",
        after_quote="€10 per user / month",
        source_url="https://checkwise.example/pricing",
        section_label="Pricing > Team",
        verification=("verified_exact", "verified_exact"),
        stance=stance,
        rationale="Agencies dislike per-seat creep so our flat €49 plan stays stronger.",
    )


def test_validate_synthesis_flags_numbers_comparative_superlative_and_caps_copy() -> None:
    pos = _positioning()
    approved = [_approved(Stance.counter_position, "sig_01"), _approved(Stance.ignore, "sig_02")]

    out = SynthesisOutput(
        battlecard=[
            BattlecardEntryLLM(
                signal_id="sig_01",
                competitor_move="Raised Team seat pricing to €10 while Checkwise adds beta AI.",
                stance_applied=Stance.match,  # mismatch!
                talk_track=[
                    "Checkwise costs 40% more per seat than before.",  # 40% unsupported!
                    "Use [FOUNDER TO CONFIRM: 99% uptime] as a proof point.",  # placeholder exempt!
                ],
                likely_objection="Why switch away?",
                objection_response="Our flat €49 plan avoids per-seat surprises.",
                stance_risk="Buyers focused strictly on tiny teams may not care yet.",
            )
        ],  # missing sig_02!
        copy_suggestions=[
            CopySuggestionLLM(
                signal_id="sig_01",
                placement="pricing_page",
                draft_text="The best flat-rate alternative to Checkwise for agencies.",
                why_this_supports_stance="Highlights flat €49 pricing.",
            ),
            CopySuggestionLLM(
                signal_id="sig_01",
                placement="hero_headline",
                draft_text="Flat agency pricing with zero per-seat surprises.",
                why_this_supports_stance="Supports counter-position.",
            ),
            CopySuggestionLLM(
                signal_id="sig_01",
                placement="faq",
                draft_text="Third suggestion should be truncated by copy cap.",
                why_this_supports_stance="Exceeds 2 per signal.",
            ),
        ],
        founder_to_confirm=[],
    )

    res = validate_synthesis(out, approved, pos, "Checkwise")
    assert res.needs_repair is True
    assert res.missing_signal_ids == ["sig_02"]
    assert res.stance_mismatch_ids == ["sig_01"]

    entry_flag_codes = {f.code for f in res.battlecard[0].flags}
    assert "unsupported_number" in entry_flag_codes
    # 99% inside [FOUNDER TO CONFIRM: ...] must NOT be flagged
    assert all("99" not in f.detail for f in res.battlecard[0].flags)
    unsupported = [f.detail for f in res.battlecard[0].flags if f.code == "unsupported_number"]
    assert "40%" in unsupported[0]

    assert len(res.copy_suggestions) == 2
    copy_flag_codes = {f.code for f in res.copy_suggestions[0].flags}
    assert "comparative_claim" in copy_flag_codes
    assert "unverifiable_superlative" in copy_flag_codes


@pytest.mark.parametrize(
    "stance",
    [Stance.ignore, Stance.match, Stance.counter_position, Stance.double_down],
)
def test_template_synth_all_stances_valid(stance: Stance) -> None:
    pos = _positioning()
    approved = [_approved(stance, "sig_01")]
    out = synthesize_from_templates(approved, pos, "Checkwise")
    assert len(out.battlecard) == 1
    assert out.battlecard[0].stance_applied == stance
    assert len(out.copy_suggestions) == 1
    assert len(out.copy_suggestions[0].draft_text) <= 160

    validated = validate_synthesis(out, approved, pos, "Checkwise", generator="template_fallback")
    assert validated.needs_repair is False
    assert validated.battlecard[0].generator == "template_fallback"
