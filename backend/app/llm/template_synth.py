"""Zero-token deterministic Jinja2 synthesis fallback per founder stance."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.llm.schemas import (
    ApprovedSignalInput,
    BattlecardEntryLLM,
    ChangeType,
    CopyPlacement,
    CopySuggestionLLM,
    FounderPositioning,
    SynthesisOutput,
)

TEMPLATES_DIR = Path(__file__).resolve().parent / "prompts" / "templates"


def _humanize_change_type(value: ChangeType | str) -> str:
    raw = value.value if isinstance(value, ChangeType) else str(value)
    return raw.replace("_", " ")


_ENV = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=False,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
_ENV.filters["humanize"] = _humanize_change_type


def _clip(text: str, max_len: int) -> str:
    cleaned = " ".join(text.split()).strip()
    if len(cleaned) <= max_len:
        return cleaned
    if max_len <= 1:
        return cleaned[:max_len]
    cut = cleaned[: max_len - 1].rsplit(" ", 1)[0]
    if not cut:
        cut = cleaned[: max_len - 1]
    return f"{cut}…"


def _parse_battlecard_text(rendered: str) -> tuple[str, list[str], str, str, str]:
    competitor_move = ""
    talk_track: list[str] = []
    likely_objection = ""
    objection_response = ""
    stance_risk = ""
    in_talk_track = False

    for line in rendered.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("Competitor move:"):
            in_talk_track = False
            competitor_move = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("Talk track:"):
            in_talk_track = True
        elif in_talk_track and stripped.startswith("- "):
            item = stripped[2:].strip().strip('"')
            talk_track.append(item)
        elif stripped.startswith("Likely objection:"):
            in_talk_track = False
            likely_objection = stripped.split(":", 1)[1].strip().strip('"')
        elif stripped.startswith("Response:"):
            in_talk_track = False
            objection_response = stripped.split(":", 1)[1].strip().strip('"')
        elif stripped.startswith("Stance risk:"):
            in_talk_track = False
            stance_risk = stripped.split(":", 1)[1].strip()

    return competitor_move, talk_track, likely_objection, objection_response, stance_risk


def synthesize_from_templates(
    approved: Sequence[ApprovedSignalInput],
    positioning: FounderPositioning,
    competitor_name: str,
) -> SynthesisOutput:
    """Render deterministic battlecard entries and copy drafts without calling an LLM."""
    battlecard: list[BattlecardEntryLLM] = []
    copy_suggestions: list[CopySuggestionLLM] = []
    founder_to_confirm: list[str] = [
        "Verify any [FOUNDER TO CONFIRM: ...] proof points before sending to prospects."
    ]

    valid_placements: set[str] = {
        "hero_headline",
        "hero_subheadline",
        "pricing_page",
        "comparison_page",
        "faq",
        "sales_email_snippet",
    }

    for sig in approved:
        bc_tmpl = _ENV.get_template(f"{sig.stance.value}.j2")
        rendered_bc = bc_tmpl.render(
            s=sig,
            p=positioning,
            competitor=competitor_name,
            rationale=sig.rationale,
        )
        move, track, objection, response, risk = _parse_battlecard_text(rendered_bc)
        clipped_track = [_clip(item, 220) for item in track[:4]]
        while len(clipped_track) < 2:
            clipped_track.append(_clip(sig.rationale, 220))

        battlecard.append(
            BattlecardEntryLLM(
                signal_id=sig.signal_id,
                competitor_move=_clip(move, 200),
                stance_applied=sig.stance,
                talk_track=clipped_track,
                likely_objection=_clip(objection, 200),
                objection_response=_clip(response, 300),
                stance_risk=_clip(risk, 200),
            )
        )

        copy_tmpl = _ENV.get_template(f"copy_{sig.stance.value}.j2")
        rendered_copy = copy_tmpl.render(
            s=sig,
            p=positioning,
            competitor=competitor_name,
            rationale=sig.rationale,
        ).strip()
        parts = [part.strip() for part in rendered_copy.split("|", 2)]
        placement_raw = parts[0] if len(parts) == 3 else "pricing_page"
        placement: CopyPlacement = (
            placement_raw  # type: ignore[assignment]
            if placement_raw in valid_placements
            else "pricing_page"
        )
        draft_text = _clip(parts[1] if len(parts) >= 2 else rendered_copy, 160)
        why_supports = _clip(
            parts[2] if len(parts) == 3 else f"Aligns with {sig.stance.value} stance.",
            200,
        )
        if len(copy_suggestions) < 12:
            copy_suggestions.append(
                CopySuggestionLLM(
                    signal_id=sig.signal_id,
                    placement=placement,
                    draft_text=draft_text,
                    why_this_supports_stance=why_supports,
                )
            )

    return SynthesisOutput(
        battlecard=battlecard,
        copy_suggestions=copy_suggestions,
        founder_to_confirm=founder_to_confirm,
    )
