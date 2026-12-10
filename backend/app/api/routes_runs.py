"""Run lifecycle, inspection, retry, deletion, and audit export endpoints."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse
from limits import parse as parse_limit
from pydantic import BaseModel, ConfigDict, Field
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.wrappers import Limit

from app.core.audit import (
    append_audit,
    build_audit_log,
    compute_cognitive_metrics,
    render_audit_markdown,
    render_battlecard_markdown,
)
from app.core.orchestrator import (
    execute_ingest_diff_classify,
    execute_retry_classification,
    resolve_demo_replay_path,
)
from app.core.ratelimit import live_rate_limit_string
from app.core.redaction import redact_value
from app.core.state_machine import RunState, require_state
from app.core.telemetry import RunTelemetry
from app.db.models import RunRow, utcnow
from app.db.repo import RunRepository
from app.ingest.demo_loader import load_scenario
from app.ingest.url_guard import UrlGuardError, canonicalize_url, validate_url_static
from app.llm.registry import ByokConfig, ByokProviderName
from app.llm.router import LLMRouter
from app.llm.schemas import FounderPositioning, TokensSource, TokenUsage
from app.settings import Settings
from app.settings import settings as default_settings

router = APIRouter(prefix="/api/runs", tags=["runs"])

_ALLOWED_BYOK_PROVIDERS: dict[str, ByokProviderName] = {
    "groq": "groq",
    "gemini": "gemini",
    "openrouter": "openrouter",
}
_VALID_TOKEN_SOURCES: set[str] = {"provider", "estimated", "recorded"}


MAX_PASTED_BYTES = 200 * 1024  # 204,800 bytes UTF-8 per pasted snapshot field


class PastedUrlSnapshots(BaseModel):
    """Optional pasted T-1 and/or T0 page content for a single URL."""

    model_config = ConfigDict(extra="forbid")

    t_minus_1: str | None = None
    t0: str | None = None


class CreateRunRequest(BaseModel):
    """Request payload for creating a new competitor monitoring run."""

    mode: Literal["demo", "live", "replay"] = "demo"
    scenario_id: str | None = None
    positioning: FounderPositioning | None = None
    competitor_name: str | None = None
    urls: list[str] = Field(default_factory=list, max_length=3)
    baseline_source: Literal["stored", "wayback", "pasted"] = "stored"
    pasted: dict[str, PastedUrlSnapshots] | None = None
    chaos_enabled: bool = False


def extract_byok(request: Request) -> ByokConfig | None:
    """Build an in-memory ByokConfig from stripped request state and provider header."""
    byok_key = getattr(request.state, "byok_key", None)
    if not isinstance(byok_key, str) or not byok_key.strip():
        return None

    raw_provider = (request.headers.get("x-rivaldiff-byok-provider") or "").strip().lower()
    provider = _ALLOWED_BYOK_PROVIDERS.get(raw_provider)
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="X-RivalDiff-BYOK-Provider header must be one of: groq, gemini, openrouter",
        )
    return ByokConfig(provider=provider, api_key=byok_key.strip())


def _get_settings(request: Request) -> Settings:
    active: Settings | None = getattr(request.app.state, "settings", None)
    return active or default_settings


def _get_repo(request: Request) -> RunRepository:
    repo: RunRepository | None = getattr(request.app.state, "repo", None)
    if repo is None:
        raise RuntimeError("RunRepository is not initialized on app.state")
    return repo


def _get_router(request: Request) -> LLMRouter:
    llm_router: LLMRouter | None = getattr(request.app.state, "llm_router", None)
    if llm_router is None:
        raise RuntimeError("LLMRouter is not initialized on app.state")
    return llm_router


def _enforce_live_rate_limit(request: Request, active_settings: Settings) -> None:
    limiter: Limiter | None = getattr(request.app.state, "limiter", None)
    if limiter is None or not limiter.enabled:
        return

    parsed_limit = parse_limit(live_rate_limit_string(active_settings))
    key = limiter._key_func(request)
    scope = "live_runs"
    args = [key, scope]
    if limiter._key_prefix:
        args = [limiter._key_prefix, *args]

    request.state.view_rate_limit = (parsed_limit, args)
    if not limiter.limiter.hit(parsed_limit, *args):
        raise RateLimitExceeded(
            Limit(
                limit=parsed_limit,
                key_func=limiter._key_func,
                scope=scope,
                per_method=False,
                methods=None,
                error_message=None,
                exempt_when=None,
                cost=1,
                override_defaults=True,
            )
        )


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


def _format_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat()


def _normalize_noise_report(diff_meta: dict[str, Any]) -> tuple[int, dict[str, int]]:
    raw_noise = diff_meta.get("noise_report", {})
    if isinstance(raw_noise, dict) and isinstance(raw_noise.get("by_rule"), dict):
        by_rule = {str(k): int(v) for k, v in raw_noise["by_rule"].items()}
        suppressed_count = int(raw_noise.get("suppressed_count", sum(by_rule.values())))
        return suppressed_count, by_rule
    if isinstance(raw_noise, dict):
        by_rule = {str(k): int(v) for k, v in raw_noise.items() if isinstance(v, (int, float))}
        return sum(by_rule.values()), by_rule
    return 0, {}


def _require_run_exists(repo: RunRepository, run_id: str) -> RunRow:
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run not found: {run_id}",
        )
    return run


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_run(
    payload: CreateRunRequest,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, str]:
    """Create a monitoring run and launch deterministic ingest/diff/classification."""
    active_settings = _get_settings(request)
    repo = _get_repo(request)
    llm_router = _get_router(request)
    byok = extract_byok(request)

    replay_path = None
    scenario_id: str | None = None
    pasted_snapshots: dict[str, dict[str, str | None]] | None = None

    if payload.mode in {"demo", "replay"}:
        if not payload.scenario_id or not payload.scenario_id.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="scenario_id is required when mode is 'demo' or 'replay'",
            )
        try:
            scenario = load_scenario(payload.scenario_id)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        scenario_id = scenario.id
        positioning = payload.positioning or FounderPositioning.model_validate(
            scenario.positioning.model_dump()
        )
        competitor_name = (payload.competitor_name or "").strip() or scenario.competitor_name
        urls = [u.strip() for u in payload.urls if u.strip()] or list(scenario.urls)
        replay_path = resolve_demo_replay_path(scenario.id)
    else:
        if byok is None:
            _enforce_live_rate_limit(request, active_settings)
        if payload.positioning is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="positioning is required when mode is 'live'",
            )
        if not payload.competitor_name or not payload.competitor_name.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="competitor_name is required when mode is 'live'",
            )
        cleaned_urls = [u.strip() for u in payload.urls if u.strip()]
        if not (1 <= len(cleaned_urls) <= 3):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Between 1 and 3 URLs are required when mode is 'live'",
            )
        if payload.baseline_source == "wayback":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Wayback baseline is scheduled for Phase 7 (P1); use stored or pasted.",
            )

        canonical_urls: list[str] = []
        seen_canonical: set[str] = set()
        for raw_url in cleaned_urls:
            try:
                canonical_url, _host, _port = validate_url_static(raw_url)
            except UrlGuardError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=exc.message,
                ) from exc
            if canonical_url in seen_canonical:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Duplicate URLs are not allowed in a single run.",
                )
            seen_canonical.add(canonical_url)
            canonical_urls.append(canonical_url)

        normalized_pasted: dict[str, dict[str, str | None]] = {}
        if payload.pasted:
            for raw_key, snap_in in payload.pasted.items():
                key_stripped = raw_key.strip()
                if key_stripped in seen_canonical:
                    matched_key = key_stripped
                else:
                    try:
                        matched_key = canonicalize_url(key_stripped)
                    except UrlGuardError as exc:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"Pasted key '{raw_key}' is not a valid URL: {exc.message}",
                        ) from exc
                if matched_key not in seen_canonical:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"Pasted key '{raw_key}' does not match any URL in urls.",
                    )

                t_minus_1 = (
                    snap_in.t_minus_1
                    if snap_in.t_minus_1 is not None and snap_in.t_minus_1.strip() != ""
                    else None
                )
                t0 = snap_in.t0 if snap_in.t0 is not None and snap_in.t0.strip() != "" else None
                for field_val in (t_minus_1, t0):
                    if field_val is not None and len(field_val.encode("utf-8")) > MAX_PASTED_BYTES:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=(
                                "Pasted snapshot exceeds 200 KB limit (204,800 bytes max per page)."
                            ),
                        )
                if matched_key in normalized_pasted:
                    existing_entry = normalized_pasted[matched_key]
                    if t_minus_1 is None:
                        t_minus_1 = existing_entry["t_minus_1"]
                    if t0 is None:
                        t0 = existing_entry["t0"]
                normalized_pasted[matched_key] = {"t_minus_1": t_minus_1, "t0": t0}

        if payload.baseline_source == "pasted":
            has_any_pasted = any(
                entry["t_minus_1"] is not None or entry["t0"] is not None
                for entry in normalized_pasted.values()
            )
            if not has_any_pasted:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        "At least one pasted snapshot (t_minus_1 or t0) is required "
                        "when baseline_source is 'pasted'."
                    ),
                )

        pasted_snapshots = normalized_pasted or None
        positioning = payload.positioning
        competitor_name = payload.competitor_name.strip()
        urls = canonical_urls
        scenario_id = payload.scenario_id

    chaos_enabled = bool(
        payload.chaos_enabled and active_settings.enable_chaos and payload.mode == "demo"
    )
    run = repo.create_run(
        RunRow(
            mode=payload.mode,
            scenario_id=scenario_id,
            state=RunState.CREATED.value,
            positioning_json=positioning.model_dump_json(),
            competitor_name=competitor_name,
            urls_json=json.dumps(urls, ensure_ascii=False),
            baseline_source=payload.baseline_source,
            chaos_enabled=chaos_enabled,
            expires_at=utcnow() + timedelta(days=active_settings.run_ttl_days),
        )
    )

    append_audit(
        repo,
        run.id,
        "run_created",
        "founder",
        {
            "mode": run.mode,
            "scenario_id": run.scenario_id,
            "competitor_name": run.competitor_name,
            "urls": urls,
            "baseline_source": run.baseline_source,
            "chaos_enabled": run.chaos_enabled,
        },
    )

    ingest_http_client = getattr(request.app.state, "ingest_http_client", None)
    dns_resolver = getattr(request.app.state, "dns_resolver", None)

    background_tasks.add_task(
        execute_ingest_diff_classify,
        repo,
        llm_router,
        run.id,
        app_settings=active_settings,
        byok=byok,
        replay_path=replay_path,
        pasted_snapshots=pasted_snapshots,
        ingest_http_client=ingest_http_client,
        dns_resolver=dns_resolver,
    )
    return {"run_id": run.id, "state": run.state}


@router.get("/{run_id}")
async def get_run(run_id: str, request: Request) -> dict[str, Any]:
    """Return full structured state, diff, signals, decisions, drafts, telemetry, and events."""
    repo = _get_repo(request)
    run = _require_run_exists(repo, run_id)

    snapshots = repo.list_snapshots(run_id)
    chunks = repo.list_chunks(run_id)
    signals = repo.list_signals(run_id)
    decisions = repo.list_decisions(run_id)
    drafts = repo.list_drafts(run_id)
    llm_calls = repo.list_llm_calls(run_id)
    audit_events = repo.list_audit_events(run_id)

    diff_meta: dict[str, Any] = _safe_json_loads(run.diff_meta_json, {})
    suppressed_count, by_rule = _normalize_noise_report(diff_meta)
    short_circuit = bool(
        diff_meta.get("short_circuit", run.state == RunState.NO_MATERIAL_CHANGE.value)
    )
    raw_changed_blocks = int(diff_meta.get("raw_changed_blocks", len(chunks) + suppressed_count))
    threshold = float(diff_meta.get("threshold", 0.45))

    raw_inputs: dict[str, Any] = {
        "positioning": _safe_json_loads(run.positioning_json, {}),
        "competitor_name": run.competitor_name,
        "urls": _safe_json_loads(run.urls_json, []),
        "baseline_source": run.baseline_source,
        "scenario_id": run.scenario_id,
    }
    redacted_inputs = redact_value(raw_inputs)
    inputs_payload = redacted_inputs if isinstance(redacted_inputs, dict) else raw_inputs

    raw_frug = diff_meta.get("frugality", {})
    if not isinstance(raw_frug, dict):
        raw_frug = {}
    frugality_payload = {
        "naive_tokens_clean": int(raw_frug.get("naive_tokens_clean", 0)),
        "naive_tokens_raw_html": int(raw_frug.get("naive_tokens_raw_html", 0)),
        "diff_prompt_tokens_est": int(raw_frug.get("diff_prompt_tokens_est", 0)),
        "saved_pct_clean": float(raw_frug.get("saved_pct_clean", 0.0)),
        "saved_pct_raw": float(raw_frug.get("saved_pct_raw", 0.0)),
    }

    telemetry = RunTelemetry()
    llm_call_items: list[dict[str, Any]] = []
    for call in llm_calls:
        src: TokensSource = (
            call.tokens_source  # type: ignore[assignment]
            if call.tokens_source in _VALID_TOKEN_SOURCES
            else "provider"
        )
        telemetry.add_usage(
            TokenUsage(
                prompt_tokens=call.prompt_tokens,
                completion_tokens=call.completion_tokens,
                reasoning_tokens=call.reasoning_tokens,
                tokens_source=src,
            ),
            succeeded=(call.status == "ok"),
        )
        llm_call_items.append(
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

    founder_to_confirm = diff_meta.get("founder_to_confirm", [])
    if not isinstance(founder_to_confirm, list):
        founder_to_confirm = []

    material_chunk_ids = [chunk.id for chunk in chunks if chunk.material]
    redesign_warning = bool(diff_meta.get("redesign_warning", len(material_chunk_ids) > 40))

    raw_promo_ids = diff_meta.get("promo_chunk_ids", [])
    promo_chunk_ids = [str(x) for x in raw_promo_ids] if isinstance(raw_promo_ids, list) else []

    raw_langs = diff_meta.get("snapshot_langs", {})
    snapshot_langs = (
        {str(k): str(v) for k, v in raw_langs.items()} if isinstance(raw_langs, dict) else {}
    )

    raw_non_en = diff_meta.get("non_english_langs", {})
    non_english_langs = (
        {str(k): str(v) for k, v in raw_non_en.items()} if isinstance(raw_non_en, dict) else {}
    )

    raw_low_content = diff_meta.get("low_content_urls", [])
    low_content_urls = (
        [str(x) for x in raw_low_content] if isinstance(raw_low_content, list) else []
    )

    raw_bot_wall = diff_meta.get("bot_wall_urls", [])
    bot_wall_urls = [str(x) for x in raw_bot_wall] if isinstance(raw_bot_wall, list) else []

    raw_robots_blocked = diff_meta.get("robots_blocked_urls", [])
    robots_blocked_urls = (
        [str(x) for x in raw_robots_blocked] if isinstance(raw_robots_blocked, list) else []
    )

    raw_ingest_errors = diff_meta.get("ingest_errors", [])
    ingest_errors = (
        [
            {
                "url": str(item.get("url", "")),
                "code": str(item.get("code", "")),
                "message": str(item.get("message", "")),
            }
            for item in raw_ingest_errors
            if isinstance(item, dict)
        ]
        if isinstance(raw_ingest_errors, list)
        else []
    )

    return {
        "run_id": run.id,
        "mode": run.mode,
        "scenario_id": run.scenario_id,
        "state": run.state,
        "chaos_enabled": run.chaos_enabled,
        "error_message": run.error_message,
        "created_at": _format_iso(run.created_at),
        "updated_at": _format_iso(run.updated_at),
        "expires_at": _format_iso(run.expires_at),
        "inputs": inputs_payload,
        "snapshots": [
            {
                "id": snap.id,
                "url": snap.url,
                "role": snap.role,
                "source": snap.source,
                "fetched_at": _format_iso(snap.fetched_at),
                "http_status": snap.http_status,
                "robots_allowed": snap.robots_allowed,
                "raw_sha256": snap.raw_sha256,
                "text_sha256": snap.text_sha256,
                "blocks": _safe_json_loads(snap.blocks_json, []),
                "pii_redactions": _safe_json_loads(snap.pii_redactions_json, {}),
            }
            for snap in snapshots
        ],
        "diff": {
            "raw_changed_blocks": raw_changed_blocks,
            "threshold": threshold,
            "short_circuit": short_circuit,
            "noise_report": {
                "suppressed_count": suppressed_count,
                "by_rule": by_rule,
            },
            "chunks": [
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
            ],
            "material_chunk_ids": material_chunk_ids,
            "uncovered_chunk_ids": list(diff_meta.get("uncovered_chunk_ids", [])),
            "overflow_chunk_ids": list(diff_meta.get("overflow_chunk_ids", [])),
            "unclassified_chunk_ids": list(diff_meta.get("unclassified_chunk_ids", [])),
            "redesign_warning": redesign_warning,
            "promo_chunk_ids": promo_chunk_ids,
            "snapshot_langs": snapshot_langs,
            "non_english_langs": non_english_langs,
            "low_content_urls": low_content_urls,
            "bot_wall_urls": bot_wall_urls,
            "robots_blocked_urls": robots_blocked_urls,
            "ingest_errors": ingest_errors,
        },
        "signals": [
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
            for sig in signals
        ],
        "decisions": [
            {
                "signal_id": dec.signal_id,
                "gut_verdict": dec.gut_verdict,
                "gut_skipped": dec.gut_skipped,
                "gut_at": _format_iso(dec.gut_at),
                "verdict": dec.verdict,
                "stance": dec.stance,
                "rationale": dec.rationale,
                "override_change_type": dec.override_change_type,
                "override_severity": dec.override_severity,
                "manually_verified_quote": dec.manually_verified_quote,
                "time_on_signal_ms": dec.time_on_signal_ms,
                "decided_at": _format_iso(dec.decided_at),
            }
            for dec in decisions
        ],
        "drafts": [
            {
                "id": draft.id,
                "signal_id": draft.signal_id,
                "kind": draft.kind,
                "content": _safe_json_loads(draft.content_json, {}),
                "flags": _safe_json_loads(draft.flags_json, []),
                "review_status": draft.review_status,
                "edited_text": draft.edited_text,
                "reviewed_at": _format_iso(draft.reviewed_at),
                "generator": draft.generator,
            }
            for draft in drafts
        ],
        "founder_to_confirm": founder_to_confirm,
        "llm_calls": llm_call_items,
        "frugality": frugality_payload,
        "telemetry": telemetry.model_dump(),
        "cognitive_metrics": compute_cognitive_metrics(signals, decisions),
        "events": [
            {
                "seq": ev.seq,
                "ts": _format_iso(ev.ts),
                "type": ev.type,
                "actor": ev.actor,
                "payload": _safe_json_loads(ev.payload_json, {}),
                "prev_hash": ev.prev_hash,
                "hash": ev.hash,
            }
            for ev in audit_events
        ],
    }


@router.delete("/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_run(run_id: str, request: Request) -> Response:
    """Delete a run and all associated child records."""
    repo = _get_repo(request)
    if not repo.delete_run(run_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run not found: {run_id}",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{run_id}/retry-classification", status_code=status.HTTP_202_ACCEPTED)
async def retry_classification(
    run_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, str]:
    """Retry Call 1 signal classification when a run is paused in LLM_UNAVAILABLE."""
    active_settings = _get_settings(request)
    repo = _get_repo(request)
    llm_router = _get_router(request)
    byok = extract_byok(request)

    require_state(repo, run_id, {RunState.LLM_UNAVAILABLE}, "retry_classification")

    background_tasks.add_task(
        execute_retry_classification,
        repo,
        llm_router,
        run_id,
        app_settings=active_settings,
        byok=byok,
    )
    return {"run_id": run_id, "state": RunState.CLASSIFYING.value}


@router.get("/{run_id}/audit.json")
async def export_audit_json(run_id: str, request: Request) -> JSONResponse:
    """Append export event and return the full hash-chained v1.0 AuditLog as JSON."""
    active_settings = _get_settings(request)
    repo = _get_repo(request)
    _require_run_exists(repo, run_id)

    append_audit(repo, run_id, "export_generated", "founder", {"format": "json"})
    audit_log = build_audit_log(
        repo,
        run_id,
        app_version=request.app.version,
        git_sha=active_settings.git_sha,
    )
    return JSONResponse(content=audit_log.model_dump(mode="json"))


@router.get("/{run_id}/audit.md")
async def export_audit_markdown(run_id: str, request: Request) -> PlainTextResponse:
    """Append export event and return the rendered Decision Audit Log Markdown."""
    active_settings = _get_settings(request)
    repo = _get_repo(request)
    _require_run_exists(repo, run_id)

    append_audit(repo, run_id, "export_generated", "founder", {"format": "md"})
    audit_log = build_audit_log(
        repo,
        run_id,
        app_version=request.app.version,
        git_sha=active_settings.git_sha,
    )
    return PlainTextResponse(
        render_audit_markdown(audit_log),
        media_type="text/markdown; charset=utf-8",
    )


@router.get("/{run_id}/battlecard.md")
async def export_battlecard_markdown(run_id: str, request: Request) -> PlainTextResponse:
    """Append export event and return the rendered battlecard & copy drafts Markdown."""
    active_settings = _get_settings(request)
    repo = _get_repo(request)
    _require_run_exists(repo, run_id)

    append_audit(repo, run_id, "export_generated", "founder", {"format": "battlecard_md"})
    audit_log = build_audit_log(
        repo,
        run_id,
        app_version=request.app.version,
        git_sha=active_settings.git_sha,
    )
    return PlainTextResponse(
        render_battlecard_markdown(audit_log),
        media_type="text/markdown; charset=utf-8",
    )
