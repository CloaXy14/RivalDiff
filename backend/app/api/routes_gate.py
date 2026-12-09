"""Server-enforced Strategic Stance Gate API endpoints."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, Literal, cast

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, model_validator
from rapidfuzz import fuzz

from app.core.audit import append_audit
from app.core.state_machine import IllegalTransition, RunState, require_state, transition
from app.db.models import DiffChunkRow, RunRow, SignalRow, utcnow
from app.db.repo import RunRepository
from app.diff.engine import DiffChunk
from app.llm.schemas import ChangeType, SignalDecisionIn, Verdict
from app.llm.verifier import compute_evidence_strength

router = APIRouter(prefix="/api/runs", tags=["gate"])


class GutVerdictIn(BaseModel):
    """Founder blind Step A gut verdict or explicit skip payload."""

    model_config = ConfigDict(extra="forbid")

    gut_verdict: (
        Literal[
            "threat",
            "noise",
            "unsure",
            "material_threat",
            "ignore_noise",
            "needs_more_evidence",
        ]
        | None
    ) = None
    gut_skipped: bool = False

    @model_validator(mode="after")
    def _validate_gut(self) -> GutVerdictIn:
        if not self.gut_skipped and self.gut_verdict is None:
            raise ValueError("gut_verdict is required unless gut_skipped is true")
        return self


def _get_repo(request: Request) -> RunRepository:
    return cast(RunRepository, request.app.state.repo)


def _format_utc(dt: datetime) -> str:
    aware = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return aware.isoformat().replace("+00:00", "Z")


def _format_utc_opt(dt: datetime | None) -> str | None:
    return _format_utc(dt) if dt is not None else None


def _require_gate_state(repo: RunRepository, run_id: str, action: str) -> RunRow:
    try:
        return require_state(repo, run_id, {RunState.AWAITING_HUMAN_REVIEW}, action)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}") from exc
    except IllegalTransition as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "illegal_transition",
                "state": exc.current_state.value,
                "allowed": exc.allowed_events,
                "action": exc.event,
            },
        ) from exc


def _transition_gate(repo: RunRepository, run_id: str, event: str) -> RunState:
    try:
        return transition(repo, run_id, event)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}") from exc
    except IllegalTransition as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "illegal_transition",
                "state": exc.current_state.value,
                "allowed": exc.allowed_events,
                "action": exc.event,
            },
        ) from exc


def _chunk_row_to_model(row: DiffChunkRow) -> DiffChunk:
    raw_added: Any = json.loads(row.keywords_added_json) if row.keywords_added_json else []
    raw_removed: Any = json.loads(row.keywords_removed_json) if row.keywords_removed_json else []
    return DiffChunk.model_validate(
        {
            "chunk_id": row.id,
            "url": row.url,
            "section_label": row.section_label,
            "kind": row.kind,
            "op": row.op,
            "before_text": row.before_text,
            "after_text": row.after_text,
            "score": row.score,
            "numeric_delta": row.numeric_delta,
            "keyword_delta": row.keyword_delta,
            "keywords_added": [str(x) for x in raw_added] if isinstance(raw_added, list) else [],
            "keywords_removed": (
                [str(x) for x in raw_removed] if isinstance(raw_removed, list) else []
            ),
            "material": row.material,
        }
    )


@router.put("/{run_id}/signals/{signal_id}/gut")
async def put_gut_verdict(
    run_id: str,
    signal_id: str,
    payload: GutVerdictIn,
    request: Request,
) -> dict[str, Any]:
    """Record a blind Step A gut verdict before revealing AI commentary."""
    repo = _get_repo(request)
    _require_gate_state(repo, run_id, "gut_verdict")

    signal = repo.get_signal(run_id, signal_id)
    if signal is None:
        raise HTTPException(status_code=404, detail=f"Signal not found: {signal_id}")

    existing = repo.get_decision(run_id, signal_id)
    if existing is not None and existing.decided_at is not None:
        raise HTTPException(
            status_code=409,
            detail="Cannot change blind gut verdict after decision is saved",
        )

    gut_value = None if payload.gut_skipped else payload.gut_verdict
    row = repo.upsert_gut(
        run_id=run_id,
        signal_id=signal_id,
        gut_verdict=gut_value,
        gut_skipped=payload.gut_skipped,
        gut_at=utcnow(),
    )
    append_audit(
        repo,
        run_id,
        "gut_verdict",
        "founder",
        {
            "signal_id": signal_id,
            "gut_verdict": row.gut_verdict,
            "gut_skipped": row.gut_skipped,
        },
    )
    return {
        "run_id": run_id,
        "signal_id": signal_id,
        "gut_verdict": row.gut_verdict,
        "gut_skipped": row.gut_skipped,
        "gut_at": _format_utc_opt(row.gut_at),
    }


@router.put("/{run_id}/signals/{signal_id}/decision")
async def put_signal_decision(
    run_id: str,
    signal_id: str,
    decision: SignalDecisionIn,
    request: Request,
) -> dict[str, Any]:
    """Validate and persist the founder's Step C verdict, stance, and rationale for a signal."""
    repo = _get_repo(request)
    _require_gate_state(repo, run_id, "decision_saved")

    signal = repo.get_signal(run_id, signal_id)
    if signal is None:
        raise HTTPException(status_code=404, detail=f"Signal not found: {signal_id}")

    raw_llm: Any = json.loads(signal.llm_json) if signal.llm_json else {}
    llm_data: dict[str, Any] = raw_llm if isinstance(raw_llm, dict) else {}
    counter_obj = llm_data.get("counter_interpretation")
    counter_text = (
        str(counter_obj.get("why_you_might_ignore_this", ""))
        if isinstance(counter_obj, dict)
        else ""
    )
    ai_text = f"{llm_data.get('reasoning', '')} {counter_text}".strip()
    if (
        not signal.founder_created
        and ai_text
        and fuzz.partial_ratio(decision.rationale.casefold(), ai_text.casefold()) >= 85.0
    ):
        raise HTTPException(
            status_code=422,
            detail="Use your own words: why does this fit your buyers?",
        )

    if (
        not signal.grounded
        and decision.verdict == Verdict.material_threat
        and not decision.manually_verified_quote
    ):
        raise HTTPException(
            status_code=422,
            detail="This quote wasn't found in the source. Check the diff first.",
        )

    row = repo.upsert_decision(
        run_id=run_id,
        signal_id=signal_id,
        verdict=decision.verdict.value,
        stance=decision.stance.value if decision.stance is not None else None,
        rationale=decision.rationale,
        override_change_type=(
            decision.override_change_type.value
            if decision.override_change_type is not None
            else None
        ),
        override_severity=decision.override_severity,
        manually_verified_quote=decision.manually_verified_quote,
        time_on_signal_ms=decision.time_on_signal_ms,
        decided_at=utcnow(),
    )
    append_audit(
        repo,
        run_id,
        "decision_saved",
        "founder",
        {
            "signal_id": signal_id,
            "verdict": row.verdict,
            "stance": row.stance,
            "rationale": row.rationale,
            "override_change_type": row.override_change_type,
            "override_severity": row.override_severity,
            "manually_verified_quote": row.manually_verified_quote,
            "time_on_signal_ms": row.time_on_signal_ms,
        },
    )
    return {
        "run_id": run_id,
        "signal_id": row.signal_id,
        "gut_verdict": row.gut_verdict,
        "gut_skipped": row.gut_skipped,
        "gut_at": _format_utc_opt(row.gut_at),
        "verdict": row.verdict,
        "stance": row.stance,
        "rationale": row.rationale,
        "override_change_type": row.override_change_type,
        "override_severity": row.override_severity,
        "manually_verified_quote": row.manually_verified_quote,
        "time_on_signal_ms": row.time_on_signal_ms,
        "decided_at": _format_utc_opt(row.decided_at),
    }


@router.post("/{run_id}/chunks/{chunk_id}/promote", status_code=status.HTTP_201_CREATED)
async def promote_chunk_to_signal(
    run_id: str,
    chunk_id: str,
    request: Request,
) -> dict[str, Any]:
    """Promote an uncovered or overflow DiffChunk into a founder-created Signal."""
    repo = _get_repo(request)
    _require_gate_state(repo, run_id, "promote_chunk")

    chunk = repo.get_chunk(run_id, chunk_id)
    if chunk is None:
        raise HTTPException(status_code=404, detail=f"Diff chunk not found: {chunk_id}")

    existing_signals = repo.list_signals(run_id)
    for sig in existing_signals:
        raw_claimed: Any = json.loads(sig.chunk_ids_json) if sig.chunk_ids_json else []
        if isinstance(raw_claimed, list) and chunk_id in raw_claimed:
            raise HTTPException(
                status_code=409,
                detail=f"Chunk {chunk_id} is already claimed by signal {sig.id}",
            )

    signal_id = f"sig_{len(existing_signals) + 1:02d}"
    before_ver = "empty_ok" if chunk.op == "added" else "verified_exact"
    after_ver = "empty_ok" if chunk.op == "removed" else "verified_exact"
    diff_chunk = _chunk_row_to_model(chunk)
    evidence_strength, evidence_label = compute_evidence_strength(True, [diff_chunk])

    change_type = (
        ChangeType.pricing_shift.value
        if chunk.kind == "price"
        else ChangeType.messaging_reframe.value
    )
    headline = f"{chunk.op.capitalize()} {chunk.kind} in {chunk.section_label}"[:120]
    llm_payload: dict[str, Any] = {
        "chunk_ids": [chunk.id],
        "quote_chunk_id": chunk.id,
        "change_type": change_type,
        "severity_estimate": "medium",
        "headline": headline,
        "before_quote": chunk.before_text[:240],
        "after_quote": chunk.after_text[:240],
        "source_url": chunk.url,
        "section_label": chunk.section_label[:120],
        "reasoning": "",
        "confidence_score": 1.0,
        "counter_interpretation": {},
    }

    created = repo.add_signal(
        SignalRow(
            id=signal_id,
            run_id=run_id,
            llm_json=json.dumps(llm_payload, ensure_ascii=False),
            source_url=chunk.url,
            section_label=chunk.section_label,
            before_verification=before_ver,
            after_verification=after_ver,
            grounded=True,
            evidence_strength=evidence_strength,
            evidence_label=evidence_label,
            overconfident=False,
            provider="founder",
            model="manual",
            replayed=False,
            founder_created=True,
            chunk_ids_json=json.dumps([chunk.id], ensure_ascii=False),
        )
    )
    return {
        "id": created.id,
        "signal_id": created.id,
        "run_id": created.run_id,
        "llm": llm_payload,
        "source_url": created.source_url,
        "section_label": created.section_label,
        "before_verification": created.before_verification,
        "after_verification": created.after_verification,
        "grounded": created.grounded,
        "evidence_strength": created.evidence_strength,
        "evidence_label": created.evidence_label,
        "overconfident": created.overconfident,
        "provider": created.provider,
        "model": created.model,
        "replayed": created.replayed,
        "founder_created": created.founder_created,
        "chunk_ids": [chunk.id],
    }


@router.post("/{run_id}/decisions/submit")
async def submit_decisions(
    run_id: str,
    request: Request,
) -> dict[str, Any]:
    """Verify 100% signal decision completeness and transition run to DECISIONS_SUBMITTED."""
    repo = _get_repo(request)
    _require_gate_state(repo, run_id, "submit_decisions")

    signals = repo.list_signals(run_id)
    decisions_by_sig = {dec.signal_id: dec for dec in repo.list_decisions(run_id)}
    decided_count = sum(
        1
        for sig in signals
        if (dec := decisions_by_sig.get(sig.id)) is not None
        and dec.verdict is not None
        and dec.rationale is not None
    )
    if decided_count < len(signals):
        raise HTTPException(
            status_code=422,
            detail=f"{decided_count} of {len(signals)} decided",
        )

    next_state = _transition_gate(repo, run_id, "submit_decisions")
    verdict_mix: dict[str, int] = {
        Verdict.material_threat.value: 0,
        Verdict.ignore_noise.value: 0,
        Verdict.needs_more_evidence.value: 0,
    }
    for sig in signals:
        dec = decisions_by_sig[sig.id]
        if dec.verdict is not None:
            verdict_mix[dec.verdict] = verdict_mix.get(dec.verdict, 0) + 1

    append_audit(
        repo,
        run_id,
        "decisions_submitted",
        "founder",
        {
            "decided": decided_count,
            "total_signals": len(signals),
            "verdict_mix": verdict_mix,
        },
    )
    return {
        "run_id": run_id,
        "state": next_state.value,
        "decided": decided_count,
    }
