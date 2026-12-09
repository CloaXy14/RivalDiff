"""Prompt loading, XML escaping, frugal schema sketches, and SHA-256 versioning."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.diff.engine import DiffChunk
from app.llm.schemas import ApprovedSignalInput, ChatMessage, FounderPositioning

PROMPTS_DIR = Path(__file__).resolve().parent

CLASSIFY_PROMPT_VERSION = "classify_v1"
SYNTHESIZE_PROMPT_VERSION = "synthesize_v1"

CLASSIFY_SCHEMA_SKETCH = """{ "signals": [ { "chunk_ids": string[], "quote_chunk_id": string,
    "change_type": "pricing_shift"|"icp_pivot"|"feature_claim"|
                   "messaging_reframe"|"packaging_change",
    "severity_estimate": "low"|"medium"|"high", "headline": string(10-120),
    "before_quote": string(<=200), "after_quote": string(<=200),
    "source_url": string, "section_label": string,
    "reasoning": string(30-600), "confidence_score": number(0-1),
    "counter_interpretation": { "why_you_might_ignore_this": string(30-400),
      "alternative_explanation": "temporary_promotion"|"ab_test"|"regional_variation"|
                                 "vanity_rewording"|"beta_or_experiment"|"different_icp"|
                                 "error_or_typo"|"other",
      "evidence_that_would_confirm": string(15-300) } } ],   // max 6 signals
  "unclassified_chunk_ids": string[] }"""

SYNTHESIZE_SCHEMA_SKETCH = """{ "battlecard": [ { "signal_id": string,
    "competitor_move": string(10-200),
    "stance_applied": "ignore"|"match"|"counter_position"|"double_down",
    "talk_track": string[](2-4, each<=220), "likely_objection": string(<=200),
    "objection_response": string(<=300), "stance_risk": string(10-200) } ],
  "copy_suggestions": [ { "signal_id": string,
    "placement": "hero_headline"|"hero_subheadline"|"pricing_page"|
                 "comparison_page"|"faq"|"sales_email_snippet",
    "draft_text": string(10-160), "why_this_supports_stance": string(<=200) } ],   // max 12
  "founder_to_confirm": string[] }   // max 8, each<=200"""

_ENV = Environment(
    loader=FileSystemLoader(str(PROMPTS_DIR)),
    autoescape=False,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)


def xml_escape(value: str) -> str:
    """Escape XML special characters so third-party HTML text cannot break prompt tags."""
    return _xml_escape(value, {'"': "&quot;", "'": "&apos;"})


def _hash_messages(messages: list[ChatMessage]) -> str:
    joined = "\n---\n".join(f"{m.role}:\n{m.content}" for m in messages)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def render_classify_messages(
    positioning: FounderPositioning,
    competitor_name: str,
    chunks: Sequence[DiffChunk],
) -> tuple[list[ChatMessage], str, str]:
    """Render Call 1 system/user messages and return (messages, version, sha256)."""
    sys_tmpl = _ENV.get_template("classify_v1.system.md")
    usr_tmpl = _ENV.get_template("classify_v1.user.j2")

    escaped_pos = {
        "product_name": xml_escape(positioning.product_name),
        "positioning": xml_escape(positioning.positioning),
        "icp": xml_escape(positioning.icp),
        "key_differentiator": xml_escape(positioning.key_differentiator),
    }
    escaped_chunks: list[dict[str, Any]] = [
        {
            "chunk_id": xml_escape(c.chunk_id),
            "url": xml_escape(c.url),
            "section_label": xml_escape(c.section_label),
            "kind": xml_escape(c.kind),
            "op": xml_escape(c.op),
            "score": c.score,
            "before_text": xml_escape(c.before_text),
            "after_text": xml_escape(c.after_text),
        }
        for c in chunks
    ]

    sys_content = sys_tmpl.render(schema_sketch=CLASSIFY_SCHEMA_SKETCH).strip()
    usr_content = usr_tmpl.render(
        p=escaped_pos,
        competitor_name=xml_escape(competitor_name),
        chunks=escaped_chunks,
    ).strip()

    messages = [
        ChatMessage(role="system", content=sys_content),
        ChatMessage(role="user", content=usr_content),
    ]
    return messages, CLASSIFY_PROMPT_VERSION, _hash_messages(messages)


def render_synthesize_messages(
    positioning: FounderPositioning,
    competitor_name: str,
    approved: Sequence[ApprovedSignalInput],
) -> tuple[list[ChatMessage], str, str]:
    """Render Call 2 system/user messages and return (messages, version, sha256)."""
    sys_tmpl = _ENV.get_template("synthesize_v1.system.md")
    usr_tmpl = _ENV.get_template("synthesize_v1.user.j2")

    escaped_pos = {
        "product_name": xml_escape(positioning.product_name),
        "positioning": xml_escape(positioning.positioning),
        "icp": xml_escape(positioning.icp),
        "key_differentiator": xml_escape(positioning.key_differentiator),
    }
    escaped_approved: list[dict[str, str]] = [
        {
            "signal_id": xml_escape(s.signal_id),
            "effective_change_type": xml_escape(s.effective_change_type.value),
            "effective_severity": xml_escape(s.effective_severity),
            "headline": xml_escape(s.headline),
            "before_quote": xml_escape(s.before_quote),
            "after_quote": xml_escape(s.after_quote),
            "stance": xml_escape(s.stance.value),
            "rationale": xml_escape(s.rationale),
        }
        for s in approved
    ]

    sys_content = sys_tmpl.render(schema_sketch=SYNTHESIZE_SCHEMA_SKETCH).strip()
    usr_content = usr_tmpl.render(
        p=escaped_pos,
        competitor_name=xml_escape(competitor_name),
        approved=escaped_approved,
    ).strip()

    messages = [
        ChatMessage(role="system", content=sys_content),
        ChatMessage(role="user", content=usr_content),
    ]
    return messages, SYNTHESIZE_PROMPT_VERSION, _hash_messages(messages)
