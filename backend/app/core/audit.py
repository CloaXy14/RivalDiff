"""Tamper-evident SHA-256 audit hash chain, cognitive metrics, and export renderers."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from jinja2 import Environment, FileSystemLoader
from pydantic import BaseModel, field_validator

from app.core.redaction import redact_value
from app.core.state_machine import RunState
from app.db.models import (
    AuditEventRow,
    DecisionRow,
    DiffChunkRow,
    DraftRow,
    LLMCallRow,
    RunRow,
    SignalRow,
    SnapshotRow,
    utcnow,
)
from app.db.repo import RunRepository

GENESIS_HASH = "0" * 64

AuditEventType = Literal[
    "run_created",
    "robots_checked",
    "snapshot_captured",
    "pii_redacted",
    "diff_computed",
    "short_circuit",
    "llm_attempt",
    "signals_verified",
    "provenance_corrected",
    "gate_opened",
    "gut_verdict",
    "decision_saved",
    "decisions_submitted",
    "synthesis_completed",
    "template_fallback_used",
    "draft_reviewed",
    "export_generated",
    "run_deleted",
]

AuditActor = Literal["system", "llm", "founder"]

EXPORT_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "export"

_EXPORT_ENV = Environment(
    loader=FileSystemLoader(str(EXPORT_TEMPLATES_DIR)),
    autoescape=False,
    trim_blocks=True,
    lstrip_blocks=True,
)

_GUT_TO_VERDICT: dict[str, str] = {
    "threat": "material_threat",
    "material_threat": "material_threat",
    "noise": "ignore_noise",
    "ignore_noise": "ignore_noise",
    "unsure": "needs_more_evidence",
    "needs_more_evidence": "needs_more_evidence",
}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _format_utc_iso(dt: datetime) -> str:
    return _ensure_utc(dt).isoformat().replace("+00:00", "Z")


def _safe_json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default
    if isinstance(default, dict) and not isinstance(parsed, dict):
        return default
    if isinstance(default, list) and not isinstance(parsed, list):
        return default
    return parsed


class AuditEvent(BaseModel):
    """Single hash-chained audit event serialized into AuditLog."""

    seq: int
    ts: datetime
    type: AuditEventType
    actor: AuditActor
    payload: dict[str, Any]
    prev_hash: str
    hash: str

    @field_validator("ts", mode="after")
    @classmethod
    def _normalize_ts(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class AuditLog(BaseModel):
    """Complete v1.0 Decision Audit Log export model."""

    schema_version: Literal["1.0"] = "1.0"
    run_id: str
    app_version: str
    git_sha: str
    mode: Literal["demo", "live", "replay"]
    state_at_export: str
    created_at: datetime
    exported_at: datetime
    inputs: dict[str, Any]
    snapshots: list[dict[str, Any]]
    diff: dict[str, Any]
    ai_findings: list[dict[str, Any]]
    human_decisions: list[dict[str, Any]]
    outputs: dict[str, Any] | None
    llm_usage: dict[str, Any]
    frugality: dict[str, Any]
    cognitive_metrics: dict[str, Any]
    events: list[AuditEvent]
    chain_head: str

    @field_validator("created_at", "exported_at", mode="after")
    @classmethod
    def _normalize_dt(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


def canonical_json(obj: Any) -> str:
    """Serialize an object into canonical UTF-8 JSON with sorted keys and no extra whitespace."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def compute_event_hash(prev_hash: str, event_without_hash: dict[str, Any]) -> str:
    """Compute SHA-256 chain digest over prev_hash concatenated with canonical event JSON."""
    normalized = {k: v for k, v in event_without_hash.items() if k != "hash"}
    ts_val = normalized.get("ts")
    if isinstance(ts_val, datetime):
        normalized["ts"] = _format_utc_iso(ts_val)
    digest_input = f"{prev_hash}{canonical_json(normalized)}"
    return hashlib.sha256(digest_input.encode("utf-8")).hexdigest()


def append_audit(
    repo: RunRepository,
    run_id: str,
    event_type: AuditEventType,
    actor: AuditActor,
    payload: dict[str, Any],
) -> AuditEventRow:
    """Redact, hash-chain, and append a new audit event for a run."""
    last_event = repo.get_last_audit_event(run_id)
    if last_event is None:
        seq = 1
        prev_hash = GENESIS_HASH
    else:
        seq = last_event.seq + 1
        prev_hash = last_event.hash

    ts = utcnow()
    ts_iso = _format_utc_iso(ts)

    redacted = redact_value(payload)
    if not isinstance(redacted, dict):
        redacted = {"value": redacted}
    payload_json = canonical_json(redacted)
    normalized_payload: dict[str, Any] = json.loads(payload_json)

    event_without_hash: dict[str, Any] = {
        "seq": seq,
        "ts": ts_iso,
        "type": event_type,
        "actor": actor,
        "payload": normalized_payload,
        "prev_hash": prev_hash,
    }
    event_hash = compute_event_hash(prev_hash, event_without_hash)

    row = AuditEventRow(
        run_id=run_id,
        seq=seq,
        ts=ts,
        type=event_type,
        actor=actor,
        payload_json=payload_json,
        prev_hash=prev_hash,
        hash=event_hash,
    )
    return repo.append_audit_event(row)


def verify_audit_chain(events: Sequence[AuditEvent]) -> tuple[bool, str]:
    """Verify sequence numbering, prev_hash linking, and SHA-256 digests across events."""
    if not events:
        return False, "Audit event chain is empty."

    expected_prev_hash = GENESIS_HASH
    for expected_seq, event in enumerate(events, start=1):
        if event.seq != expected_seq:
            return False, f"Expected seq={expected_seq}, got {event.seq}."
        if event.prev_hash != expected_prev_hash:
            return (
                False,
                f"Seq {expected_seq} prev_hash mismatch: "
                f"expected {expected_prev_hash}, got {event.prev_hash}.",
            )
        event_without_hash = event.model_dump(mode="json", exclude={"hash"})
        expected_hash = compute_event_hash(expected_prev_hash, event_without_hash)
        if event.hash != expected_hash:
            return (
                False,
                f"Seq {expected_seq} hash mismatch: expected {expected_hash}, got {event.hash}.",
            )
        expected_prev_hash = expected_hash

    return True, expected_prev_hash


def compute_cognitive_metrics(
    signals: Sequence[SignalRow],
    decisions: Sequence[DecisionRow],
) -> dict[str, Any]:
    """Aggregate founder judgment, gut-to-final shift, override, and timing metrics."""
    signals_by_id = {sig.id: sig for sig in signals}
    gut_final_changed = 0
    gut_skipped = 0
    overrides = 0
    unverified_overrides = 0
    times_ms: list[int] = []
    verdict_mix: dict[str, int] = {
        "material_threat": 0,
        "ignore_noise": 0,
        "needs_more_evidence": 0,
    }

    for dec in decisions:
        if dec.gut_skipped or (dec.verdict is not None and dec.gut_verdict is None):
            gut_skipped += 1
        elif dec.gut_verdict is not None and dec.verdict is not None:
            normalized_gut = _GUT_TO_VERDICT.get(dec.gut_verdict.strip().lower(), dec.gut_verdict)
            if normalized_gut != dec.verdict:
                gut_final_changed += 1

        if dec.verdict is not None:
            verdict_mix[dec.verdict] = verdict_mix.get(dec.verdict, 0) + 1
            times_ms.append(dec.time_on_signal_ms)

        sig = signals_by_id.get(dec.signal_id)
        llm_data: dict[str, Any] = _safe_json_loads(sig.llm_json, {}) if sig is not None else {}
        ai_ct = llm_data.get("change_type")
        ai_sev = llm_data.get("severity_estimate")

        ct_overridden = dec.override_change_type is not None and (
            ai_ct is None or dec.override_change_type != ai_ct
        )
        sev_overridden = dec.override_severity is not None and (
            ai_sev is None or dec.override_severity != ai_sev
        )
        if ct_overridden or sev_overridden:
            overrides += 1

        if sig is not None and not sig.grounded:
            if dec.manually_verified_quote or dec.verdict == "material_threat":
                unverified_overrides += 1

    mean_time = round(sum(times_ms) / len(times_ms), 2) if times_ms else 0.0

    return {
        "signals_total": len(signals),
        "gut_final_changed": gut_final_changed,
        "gut_skipped": gut_skipped,
        "overrides": overrides,
        "unverified_overrides": unverified_overrides,
        "mean_time_per_signal_ms": mean_time,
        "verdict_mix": verdict_mix,
    }


def _build_inputs_section(run: RunRow) -> dict[str, Any]:
    positioning = _safe_json_loads(run.positioning_json, {})
    urls = _safe_json_loads(run.urls_json, [])
    raw_inputs: dict[str, Any] = {
        "positioning": positioning,
        "competitor_name": run.competitor_name,
        "urls": urls,
        "baseline_source": run.baseline_source,
        "scenario_id": run.scenario_id,
    }
    redacted = redact_value(raw_inputs)
    return redacted if isinstance(redacted, dict) else raw_inputs


def _build_snapshots_section(snapshots: Sequence[SnapshotRow]) -> list[dict[str, Any]]:
    return [
        {
            "id": snap.id,
            "url": snap.url,
            "role": snap.role,
            "source": snap.source,
            "fetched_at": _format_utc_iso(snap.fetched_at),
            "http_status": snap.http_status,
            "robots_allowed": snap.robots_allowed,
            "raw_sha256": snap.raw_sha256,
            "text_sha256": snap.text_sha256,
            "blocks": _safe_json_loads(snap.blocks_json, []),
            "pii_redactions": _safe_json_loads(snap.pii_redactions_json, {}),
        }
        for snap in snapshots
    ]


def _build_diff_section(
    run: RunRow,
    diff_meta: dict[str, Any],
    chunks: Sequence[DiffChunkRow],
) -> dict[str, Any]:
    raw_noise = diff_meta.get("noise_report", {})
    if isinstance(raw_noise, dict) and isinstance(raw_noise.get("by_rule"), dict):
        by_rule = {str(k): int(v) for k, v in raw_noise["by_rule"].items()}
        suppressed_count = int(raw_noise.get("suppressed_count", sum(by_rule.values())))
    elif isinstance(raw_noise, dict):
        by_rule = {str(k): int(v) for k, v in raw_noise.items() if isinstance(v, (int, float))}
        suppressed_count = sum(by_rule.values())
    else:
        by_rule = {}
        suppressed_count = 0

    material_chunks = [
        {
            "chunk_id": chunk.id,
            "url": chunk.url,
            "section_label": chunk.section_label,
            "kind": chunk.kind,
            "op": chunk.op,
            "before_text": chunk.before_text,
            "after_text": chunk.after_text,
            "score": chunk.score,
            "numeric_delta": chunk.numeric_delta,
            "keyword_delta": chunk.keyword_delta,
            "keywords_added": _safe_json_loads(chunk.keywords_added_json, []),
            "keywords_removed": _safe_json_loads(chunk.keywords_removed_json, []),
            "material": chunk.material,
        }
        for chunk in chunks
        if chunk.material
    ]

    short_circuit = bool(
        diff_meta.get("short_circuit", run.state == RunState.NO_MATERIAL_CHANGE.value)
    )
    raw_changed_blocks = int(diff_meta.get("raw_changed_blocks", len(chunks) + suppressed_count))
    threshold = float(diff_meta.get("threshold", 0.45))

    return {
        "raw_changed_blocks": raw_changed_blocks,
        "noise_report": {
            "suppressed_count": suppressed_count,
            "by_rule": by_rule,
        },
        "threshold": threshold,
        "material_chunks": material_chunks,
        "short_circuit": short_circuit,
    }


def _build_ai_findings_section(signals: Sequence[SignalRow]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for sig in signals:
        findings.append(
            {
                "signal_id": sig.id,
                "llm": _safe_json_loads(sig.llm_json, {}),
                "source_url": sig.source_url,
                "section_label": sig.section_label,
                "before_verification": sig.before_verification,
                "after_verification": sig.after_verification,
                "grounded": sig.grounded,
                "evidence_strength": sig.evidence_strength,
                "evidence_label": sig.evidence_label,
                "overconfident": sig.overconfident,
                "provider": sig.provider,
                "model": sig.model,
                "replayed": sig.replayed,
                "founder_created": sig.founder_created,
                "chunk_ids": _safe_json_loads(sig.chunk_ids_json, []),
            }
        )
    return findings


def _build_human_decisions_section(decisions: Sequence[DecisionRow]) -> list[dict[str, Any]]:
    return [
        {
            "signal_id": dec.signal_id,
            "gut_verdict": dec.gut_verdict,
            "gut_skipped": dec.gut_skipped,
            "gut_at": _format_utc_iso(dec.gut_at) if dec.gut_at is not None else None,
            "verdict": dec.verdict,
            "stance": dec.stance,
            "rationale": dec.rationale,
            "override_change_type": dec.override_change_type,
            "override_severity": dec.override_severity,
            "overrides": {
                "change_type": dec.override_change_type,
                "severity": dec.override_severity,
            },
            "manually_verified_quote": dec.manually_verified_quote,
            "time_on_signal_ms": dec.time_on_signal_ms,
            "decided_at": _format_utc_iso(dec.decided_at) if dec.decided_at is not None else None,
        }
        for dec in decisions
    ]


def _build_outputs_section(
    run: RunRow,
    diff_meta: dict[str, Any],
    drafts: Sequence[DraftRow],
) -> dict[str, Any] | None:
    founder_to_confirm = diff_meta.get("founder_to_confirm", [])
    if not isinstance(founder_to_confirm, list):
        founder_to_confirm = []

    if (
        not drafts
        and not founder_to_confirm
        and run.state not in {RunState.AWAITING_DRAFT_REVIEW.value, RunState.COMPLETED.value}
    ):
        return None

    battlecard: list[dict[str, Any]] = []
    copy_suggestions: list[dict[str, Any]] = []

    for draft in drafts:
        content = _safe_json_loads(draft.content_json, {})
        flags = _safe_json_loads(draft.flags_json, [])
        item: dict[str, Any] = {
            **content,
            "id": draft.id,
            "signal_id": draft.signal_id,
            "flags": flags if flags else content.get("flags", []),
            "review_status": draft.review_status,
            "edited_text": draft.edited_text,
            "reviewed_at": _format_utc_iso(draft.reviewed_at) if draft.reviewed_at else None,
            "generator": draft.generator,
        }
        if draft.kind == "battlecard":
            battlecard.append(item)
        else:
            copy_suggestions.append(item)

    return {
        "battlecard": battlecard,
        "copy_suggestions": copy_suggestions,
        "founder_to_confirm": founder_to_confirm,
    }


def _build_llm_usage_section(llm_calls: Sequence[LLMCallRow]) -> dict[str, Any]:
    calls: list[dict[str, Any]] = []
    successful_calls = 0
    prompt_tokens = 0
    completion_tokens = 0
    reasoning_tokens = 0

    for call in llm_calls:
        if call.status == "ok":
            successful_calls += 1
        prompt_tokens += call.prompt_tokens
        completion_tokens += call.completion_tokens
        reasoning_tokens += call.reasoning_tokens
        calls.append(
            {
                "call_no": call.call_no,
                "attempt": call.attempt,
                "provider": call.provider,
                "model": call.model,
                "tier": call.tier,
                "status": call.status,
                "http_status": call.http_status,
                "latency_ms": call.latency_ms,
                "prompt_tokens": call.prompt_tokens,
                "completion_tokens": call.completion_tokens,
                "reasoning_tokens": call.reasoning_tokens,
                "tokens_source": call.tokens_source,
                "fallback_reason": call.fallback_reason,
                "prompt_version": call.prompt_version,
                "prompt_sha256": call.prompt_sha256,
                "byok": call.byok,
                "chaos_injected": call.chaos_injected,
                "replayed": call.replayed,
            }
        )

    return {
        "calls": calls,
        "totals": {
            "successful_calls": successful_calls,
            "total_attempts": len(llm_calls),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "reasoning_tokens": reasoning_tokens,
        },
        "cost_eur": 0.0,
    }


def _build_frugality_section(diff_meta: dict[str, Any]) -> dict[str, Any]:
    raw_frug = diff_meta.get("frugality", {})
    if not isinstance(raw_frug, dict):
        raw_frug = {}
    return {
        "naive_tokens_clean": int(raw_frug.get("naive_tokens_clean", 0)),
        "naive_tokens_raw_html": int(raw_frug.get("naive_tokens_raw_html", 0)),
        "diff_prompt_tokens_est": int(raw_frug.get("diff_prompt_tokens_est", 0)),
        "saved_pct_clean": float(raw_frug.get("saved_pct_clean", 0.0)),
        "saved_pct_raw": float(raw_frug.get("saved_pct_raw", 0.0)),
    }


def build_audit_log(
    repo: RunRepository,
    run_id: str,
    *,
    app_version: str = "0.1.0",
    git_sha: str = "",
) -> AuditLog:
    """Build the complete v1.0 AuditLog payload from persisted run artifacts."""
    run = repo.get_run(run_id)
    if run is None:
        raise KeyError(f"Run not found: {run_id}")

    snapshots = repo.list_snapshots(run_id)
    chunks = repo.list_chunks(run_id)
    signals = repo.list_signals(run_id)
    decisions = repo.list_decisions(run_id)
    drafts = repo.list_drafts(run_id)
    llm_calls = repo.list_llm_calls(run_id)
    audit_rows = repo.list_audit_events(run_id)

    diff_meta: dict[str, Any] = _safe_json_loads(run.diff_meta_json, {})
    events = [
        AuditEvent.model_validate(
            {
                "seq": row.seq,
                "ts": _ensure_utc(row.ts),
                "type": row.type,
                "actor": row.actor,
                "payload": _safe_json_loads(row.payload_json, {}),
                "prev_hash": row.prev_hash,
                "hash": row.hash,
            }
        )
        for row in audit_rows
    ]
    chain_head = events[-1].hash if events else GENESIS_HASH

    mode_val: Literal["demo", "live", "replay"] = (
        run.mode  # type: ignore[assignment]
        if run.mode in {"demo", "live", "replay"}
        else "demo"
    )

    return AuditLog(
        schema_version="1.0",
        run_id=run.id,
        app_version=app_version,
        git_sha=git_sha,
        mode=mode_val,
        state_at_export=run.state,
        created_at=_ensure_utc(run.created_at),
        exported_at=utcnow(),
        inputs=_build_inputs_section(run),
        snapshots=_build_snapshots_section(snapshots),
        diff=_build_diff_section(run, diff_meta, chunks),
        ai_findings=_build_ai_findings_section(signals),
        human_decisions=_build_human_decisions_section(decisions),
        outputs=_build_outputs_section(run, diff_meta, drafts),
        llm_usage=_build_llm_usage_section(llm_calls),
        frugality=_build_frugality_section(diff_meta),
        cognitive_metrics=compute_cognitive_metrics(signals, decisions),
        events=events,
        chain_head=chain_head,
    )


def render_audit_markdown(audit_log: AuditLog) -> str:
    """Render an AuditLog into human-readable Markdown via app/export/audit_md.j2."""
    template = _EXPORT_ENV.get_template("audit_md.j2")
    return template.render(audit=audit_log.model_dump(mode="json"))


def render_battlecard_markdown(audit_log: AuditLog) -> str:
    """Render battlecard and copy drafts from an AuditLog via app/export/battlecard_md.j2."""
    template = _EXPORT_ENV.get_template("battlecard_md.j2")
    return template.render(audit=audit_log.model_dump(mode="json"))
