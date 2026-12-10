"""Pipeline orchestrator executing Stages 1-3 and Stage 5 across the state machine."""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import httpx

from app.core.audit import append_audit
from app.core.redaction import redact_str
from app.core.state_machine import RunState, require_state, transition
from app.core.telemetry import (
    CALL1_MAX_OUTPUT_TOKENS,
    CALL2_MAX_OUTPUT_TOKENS,
    compute_frugality,
    estimate_messages_tokens,
    pack_chunks_for_classification,
    pack_signals_for_synthesis,
)
from app.db.models import (
    BaselineRow,
    DiffChunkRow,
    DraftRow,
    LLMCallRow,
    RunRow,
    SignalRow,
    SnapshotRow,
    utcnow,
)
from app.db.repo import RunRepository
from app.diff.engine import DiffChunk, DiffResult, run_diff
from app.diff.materiality import find_promo_chunk_ids
from app.ingest.demo_loader import (
    DEFAULT_SCENARIOS_DIR,
    SCENARIO_ALIASES,
    DemoScenario,
    load_scenario,
    load_scenario_snapshots,
)
from app.ingest.extractor import CURRENCY_RE, Block, ExtractionResult, extract_blocks
from app.ingest.fetcher import FetchError, LiveFetcher
from app.ingest.pii import scrub_extraction_result, scrub_href_value, scrub_text
from app.ingest.robots import RobotsChecker
from app.ingest.url_guard import (
    DnsResolver,
    HostRateLimiter,
    UrlGuardError,
    canonicalize_url,
    resolve_and_validate_url,
)
from app.llm.prompts import render_classify_messages, render_synthesize_messages
from app.llm.providers.base import ReplayUnavailableError
from app.llm.providers.replay import ReplayProvider
from app.llm.registry import ByokConfig
from app.llm.router import (
    AttemptRecord,
    LLMRouter,
    LLMUnavailableError,
    RunContext,
    extract_json_object,
)
from app.llm.schemas import (
    ApprovedSignalInput,
    ChangeType,
    ClassificationOutput,
    FounderPositioning,
    Severity,
    Stance,
    Verdict,
    VerificationStatus,
)
from app.llm.synthesis_validators import (
    merge_missing_entries_with_fallback,
    validate_synthesis,
)
from app.llm.template_synth import synthesize_from_templates
from app.llm.verifier import verify_classification
from app.settings import Settings


def resolve_demo_replay_path(scenario_id: str) -> Path | None:
    """Resolve the cached Call 1 replay artifact path for a demo scenario, if it exists."""
    cleaned = scenario_id.strip()
    if not cleaned:
        return None
    canonical = SCENARIO_ALIASES.get(cleaned.lower(), cleaned)
    if Path(canonical).name != canonical or canonical.startswith("_"):
        return None
    base_dir = DEFAULT_SCENARIOS_DIR.resolve()
    scenario_dir = (base_dir / canonical).resolve()
    if scenario_dir.parent != base_dir:
        return None
    manifest_path = scenario_dir / "scenario.json"
    if not manifest_path.is_file():
        return None
    scenario = DemoScenario.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    if not scenario.replay:
        return None
    replay_candidate = (scenario_dir / scenario.replay).resolve()
    if not replay_candidate.is_relative_to(scenario_dir) or not replay_candidate.is_file():
        return None
    return replay_candidate


def _resolve_scenario_dir(scenario_id: str) -> Path:
    canonical = SCENARIO_ALIASES.get(scenario_id.strip().lower(), scenario_id.strip())
    return (DEFAULT_SCENARIOS_DIR.resolve() / canonical).resolve()


def _parse_iso_dt(raw: str) -> datetime:
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return utcnow()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed: Any = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {str(k): v for k, v in parsed.items()}


def _load_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed: Any = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if str(item).strip()]


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _sanitize_error_text(raw: str) -> str:
    """Redact API keys/tokens and raw or percent-encoded PII from error text/URLs."""
    return scrub_href_value(redact_str(raw)).text


def _adapt_dns_resolver(resolver: Any) -> DnsResolver | None:
    """Normalize either IP-string lists or socket.getaddrinfo tuples into list[str]."""
    if resolver is None:
        return None

    def _wrapped(host: str, port: int) -> list[str]:
        raw = resolver(host, port)
        ips: list[str] = []
        seen: set[str] = set()
        for item in raw:
            if isinstance(item, str):
                ip_str = item
            elif isinstance(item, tuple) and len(item) >= 5 and isinstance(item[4], tuple):
                ip_str = str(item[4][0])
            else:
                ip_str = str(item)
            if ip_str not in seen:
                seen.add(ip_str)
                ips.append(ip_str)
        return ips

    return _wrapped


_HTML_TAG_RE = re.compile(
    r"<(?:html|body|div|p|h[1-6]|ul|ol|li|table|tr|section|article|main|header|nav|span|a|button)\b",
    re.IGNORECASE,
)
_MD_HEADING_RE = re.compile(r"^#{1,4}\s+(.+)$")
_BULLET_LINE_RE = re.compile(r"^(?:[-*]|\u2022)\s+(.+)$")


def _extract_pasted_blocks(text: str, canonical_url: str) -> ExtractionResult:
    """Extract deterministic blocks from pasted HTML or plain copied SPA text."""
    if _HTML_TAG_RE.search(text):
        return extract_blocks(text, canonical_url)

    fragments: list[str] = []
    for raw_line in re.split(r"\r?\n", text):
        line = raw_line.strip()
        if not line:
            continue
        md_match = _MD_HEADING_RE.match(line)
        if md_match is not None:
            fragments.append(f"<h2>{html.escape(md_match.group(1).strip())}</h2>")
            continue
        bullet_match = _BULLET_LINE_RE.match(line)
        if bullet_match is not None:
            fragments.append(f"<ul><li>{html.escape(bullet_match.group(1).strip())}</li></ul>")
            continue
        if len(line) <= 60 and not line.endswith(".") and not CURRENCY_RE.search(line):
            fragments.append(f"<h2>{html.escape(line)}</h2>")
        else:
            fragments.append(f"<p>{html.escape(line)}</p>")

    wrapped_html = f"<html><body>{''.join(fragments)}</body></html>"
    return extract_blocks(wrapped_html, canonical_url)


def _reconstruct_extraction_result(row: SnapshotRow) -> ExtractionResult:
    """Reconstruct a PII-scrubbed ExtractionResult from a stored SnapshotRow."""
    try:
        raw_blocks: Any = json.loads(row.blocks_json) if row.blocks_json else []
    except (json.JSONDecodeError, TypeError):
        raw_blocks = []
    blocks = (
        [Block.model_validate(item) for item in raw_blocks if isinstance(item, dict)]
        if isinstance(raw_blocks, list)
        else []
    )
    total_text_chars = sum(len(block.text) for block in blocks)
    low_content = total_text_chars < 300 or len(blocks) < 8
    return ExtractionResult(
        url=row.url,
        blocks=blocks,
        low_content=low_content,
        total_text_chars=total_text_chars,
        lang=None,
    )


def _row_to_diff_chunk(row: DiffChunkRow) -> DiffChunk:
    raw_added: Any = json.loads(row.keywords_added_json) if row.keywords_added_json else []
    raw_removed: Any = json.loads(row.keywords_removed_json) if row.keywords_removed_json else []
    keywords_added = [str(item) for item in raw_added] if isinstance(raw_added, list) else []
    keywords_removed = [str(item) for item in raw_removed] if isinstance(raw_removed, list) else []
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
            "keywords_added": keywords_added,
            "keywords_removed": keywords_removed,
            "material": row.material,
        }
    )


def _to_severity(value: object) -> Severity:
    if value == "low":
        return "low"
    if value == "high":
        return "high"
    return "medium"


def _to_verification_status(value: str) -> VerificationStatus:
    if value == "verified_exact":
        return "verified_exact"
    if value == "verified_normalized":
        return "verified_normalized"
    if value == "empty_ok":
        return "empty_ok"
    return "unverified"


def _to_run_mode(value: str) -> Literal["demo", "live", "replay"]:
    if value == "live":
        return "live"
    if value == "replay":
        return "replay"
    return "demo"


def _persist_llm_attempts(
    repo: RunRepository,
    run_id: str,
    call_no: int,
    attempts: Sequence[AttemptRecord],
) -> None:
    if not attempts:
        return
    rows = [
        LLMCallRow(
            run_id=run_id,
            call_no=call_no,
            attempt=att.attempt,
            provider=att.provider_id,
            model=att.model,
            tier=att.tier,
            status=att.status,
            http_status=att.http_status,
            latency_ms=att.latency_ms,
            prompt_tokens=att.usage.prompt_tokens,
            completion_tokens=att.usage.completion_tokens,
            reasoning_tokens=att.usage.reasoning_tokens,
            tokens_source=att.usage.tokens_source,
            fallback_reason=att.fallback_reason,
            prompt_version=att.prompt_version,
            prompt_sha256=att.prompt_sha256,
            byok=att.byok,
            chaos_injected=att.chaos_injected,
            replayed=att.replayed,
        )
        for att in attempts
    ]
    repo.add_llm_calls(rows)
    for att in attempts:
        append_audit(
            repo,
            run_id,
            "llm_attempt",
            "llm",
            {
                "call_no": call_no,
                "attempt": att.attempt,
                "provider": att.provider_id,
                "model": att.model,
                "tier": att.tier,
                "status": att.status,
                "http_status": att.http_status,
                "latency_ms": att.latency_ms,
                "prompt_tokens": att.usage.prompt_tokens,
                "completion_tokens": att.usage.completion_tokens,
                "reasoning_tokens": att.usage.reasoning_tokens,
                "tokens_source": att.usage.tokens_source,
                "fallback_reason": att.fallback_reason,
                "prompt_version": att.prompt_version,
                "prompt_sha256": att.prompt_sha256,
                "byok": att.byok,
                "chaos_injected": att.chaos_injected,
                "replayed": att.replayed,
            },
        )


async def _run_classification_stage(
    repo: RunRepository,
    router: LLMRouter,
    run: RunRow,
    material_chunks: Sequence[DiffChunk],
    *,
    byok: ByokConfig | None = None,
    replay_path: Path | None = None,
    diff: DiffResult | None = None,
    snapshot_pairs: Sequence[tuple[ExtractionResult, ExtractionResult]] | None = None,
    raw_html_pairs: Sequence[tuple[str, str]] | None = None,
) -> RunState:
    """Execute Call 1 classification (or replay), verify citations, and open the gate."""
    run_id = run.id
    positioning = FounderPositioning.model_validate_json(run.positioning_json)
    base_messages, _, _ = render_classify_messages(positioning, run.competitor_name, [])
    base_tokens = estimate_messages_tokens(base_messages)
    included_chunks, overflow_chunks = pack_chunks_for_classification(material_chunks, base_tokens)
    overflow_chunk_ids = [chunk.chunk_id for chunk in overflow_chunks]

    messages, prompt_version, prompt_sha256 = render_classify_messages(
        positioning,
        run.competitor_name,
        included_chunks,
    )

    existing_meta = _load_json_dict(run.diff_meta_json)
    raw_changed_blocks = (
        diff.raw_changed_blocks
        if diff is not None
        else int(existing_meta.get("raw_changed_blocks", len(material_chunks)))
    )
    noise_report = diff.noise_report if diff is not None else existing_meta.get("noise_report", {})

    if snapshot_pairs is not None and raw_html_pairs is not None:
        frugality_dict = compute_frugality(
            messages[0].content,
            run.positioning_json,
            snapshot_pairs,
            raw_html_pairs,
            messages[1].content,
            short_circuit=False,
        ).model_dump(mode="json")
    elif isinstance(existing_meta.get("frugality"), dict):
        frugality_dict = existing_meta["frugality"]
    else:
        frugality_dict = compute_frugality(
            messages[0].content,
            run.positioning_json,
            [],
            [],
            messages[1].content,
            short_circuit=False,
        ).model_dump(mode="json")

    unavailable_meta: dict[str, Any] = dict(existing_meta)
    unavailable_meta.update(
        {
            "raw_changed_blocks": raw_changed_blocks,
            "noise_report": noise_report,
            "threshold": 0.45,
            "short_circuit": False,
            "frugality": frugality_dict,
            "overflow_chunk_ids": overflow_chunk_ids,
        }
    )

    if run.mode == "replay":
        rp = replay_path or resolve_demo_replay_path(run.scenario_id or "")
        if rp is None or not rp.is_file():
            repo.update_run_diff_meta(run_id, unavailable_meta)
            transition(repo, run_id, "llm_unavailable")
            return RunState.LLM_UNAVAILABLE
        try:
            artifact, replay_resp = ReplayProvider.load(rp)
            parsed = ClassificationOutput.model_validate_json(extract_json_object(replay_resp.text))
        except (ReplayUnavailableError, ValueError):
            repo.update_run_diff_meta(run_id, unavailable_meta)
            transition(repo, run_id, "llm_unavailable")
            return RunState.LLM_UNAVAILABLE

        attempts = [
            AttemptRecord(
                attempt=1,
                provider_id=artifact.provider,
                model=artifact.model,
                tier="free",
                status="ok",
                http_status=200,
                latency_ms=0,
                usage=replay_resp.usage,
                fallback_reason="demo_replay",
                prompt_version=prompt_version or artifact.prompt_version,
                prompt_sha256=prompt_sha256 or artifact.prompt_sha256,
                replayed=True,
            )
        ]
        provider_id = artifact.provider
        model = artifact.model
        replayed = True
    else:
        resolved_replay = replay_path or (
            resolve_demo_replay_path(run.scenario_id) if run.scenario_id else None
        )
        if resolved_replay is not None and not resolved_replay.is_file():
            resolved_replay = None
        try:
            router_res = await router.call_structured(
                "classify",
                messages,
                ClassificationOutput,
                RunContext(
                    mode=_to_run_mode(run.mode),
                    byok=byok,
                    chaos_enabled=run.chaos_enabled,
                    replay_path=resolved_replay,
                    scenario_id=run.scenario_id,
                ),
                max_output_tokens=CALL1_MAX_OUTPUT_TOKENS,
                prompt_version=prompt_version,
                prompt_sha256=prompt_sha256,
            )
        except LLMUnavailableError as exc:
            _persist_llm_attempts(repo, run_id, 1, exc.attempts)
            repo.update_run_diff_meta(run_id, unavailable_meta)
            transition(repo, run_id, "llm_unavailable")
            return RunState.LLM_UNAVAILABLE

        parsed = router_res.parsed
        attempts = router_res.attempts
        provider_id = router_res.provider_id
        model = router_res.model
        replayed = router_res.replayed

    _persist_llm_attempts(repo, run_id, 1, attempts)

    cls_res = verify_classification(parsed, included_chunks)
    signal_rows = [
        SignalRow(
            id=sig.signal_id,
            run_id=run_id,
            llm_json=sig.llm.model_dump_json(),
            source_url=sig.source_url,
            section_label=sig.section_label,
            before_verification=sig.before_verification,
            after_verification=sig.after_verification,
            grounded=sig.grounded,
            evidence_strength=sig.evidence_strength,
            evidence_label=sig.evidence_label,
            overconfident=sig.overconfident,
            provider=provider_id,
            model=model,
            replayed=replayed,
            founder_created=False,
            chunk_ids_json=json.dumps(sig.llm.chunk_ids, ensure_ascii=False),
        )
        for sig in cls_res.signals
    ]
    repo.replace_signals(run_id, signal_rows)

    for corr in cls_res.provenance_corrections:
        append_audit(
            repo,
            run_id,
            "provenance_corrected",
            "system",
            corr.model_dump(mode="json"),
        )

    append_audit(
        repo,
        run_id,
        "signals_verified",
        "system",
        {
            "signals_count": len(cls_res.signals),
            "grounded_count": sum(1 for sig in cls_res.signals if sig.grounded),
            "ungrounded_count": sum(1 for sig in cls_res.signals if not sig.grounded),
            "rejected_signals_count": cls_res.rejected_signals_count,
            "duplicate_chunk_ids": cls_res.duplicate_chunk_ids,
            "unclassified_chunk_ids": cls_res.unclassified_chunk_ids,
            "uncovered_chunk_ids": cls_res.uncovered_chunk_ids,
            "overflow_chunk_ids": overflow_chunk_ids,
        },
    )

    verified_meta = dict(unavailable_meta)
    verified_meta.update(
        {
            "unclassified_chunk_ids": cls_res.unclassified_chunk_ids,
            "uncovered_chunk_ids": cls_res.uncovered_chunk_ids,
            "overflow_chunk_ids": overflow_chunk_ids,
        }
    )
    repo.update_run_diff_meta(run_id, verified_meta)

    transition(repo, run_id, "signals_verified")
    append_audit(
        repo,
        run_id,
        "gate_opened",
        "system",
        {
            "signals_count": len(cls_res.signals),
            "signal_ids": [sig.signal_id for sig in cls_res.signals],
        },
    )
    return RunState.AWAITING_HUMAN_REVIEW


async def _execute_live_ingest_diff_classify(
    repo: RunRepository,
    router: LLMRouter,
    run: RunRow,
    *,
    app_settings: Settings,
    byok: ByokConfig | None = None,
    replay_path: Path | None = None,
    pasted_snapshots: dict[str, dict[str, str | None]] | None = None,
    ingest_http_client: httpx.AsyncClient | None = None,
    dns_resolver: Callable[[str, int], Sequence[Any]] | None = None,
) -> RunState:
    """Execute live URL / pasted-baseline ingest, PII scrubbing, baseline storage, and diff."""
    run_id = run.id
    try:
        if run.baseline_source == "wayback":
            transition(
                repo,
                run_id,
                "fail",
                error_message=(
                    "Wayback baseline is scheduled for Phase 7 (P1); use stored or pasted."
                ),
            )
            return RunState.FAILED

        raw_urls = _load_json_list(run.urls_json)
        urls: list[str] = []
        seen_urls: set[str] = set()
        for raw_url in raw_urls:
            canon = canonicalize_url(raw_url)
            if canon not in seen_urls:
                seen_urls.add(canon)
                urls.append(canon)

        if not urls:
            transition(
                repo,
                run_id,
                "fail",
                error_message="At least one URL is required for live mode.",
            )
            return RunState.FAILED

        normalized_pasted: dict[str, dict[str, str | None]] = {}
        if pasted_snapshots:
            for raw_key, snap_dict in pasted_snapshots.items():
                canon_key = canonicalize_url(raw_key)
                t_minus_1_val = snap_dict.get("t_minus_1")
                t0_val = snap_dict.get("t0")
                normalized_pasted[canon_key] = {
                    "t_minus_1": (
                        t_minus_1_val
                        if isinstance(t_minus_1_val, str) and t_minus_1_val.strip() != ""
                        else None
                    ),
                    "t0": (t0_val if isinstance(t0_val, str) and t0_val.strip() != "" else None),
                }

        adapted_resolver = _adapt_dns_resolver(dns_resolver)
        rate_limiter = HostRateLimiter(min_interval_s=1.0)
        robots_checker = RobotsChecker(
            rate_limiter=rate_limiter,
            http_client=ingest_http_client,
            dns_resolver=adapted_resolver,
        )
        fetcher = LiveFetcher(
            http_client=ingest_http_client,
            dns_resolver=adapted_resolver,
            rate_limiter=rate_limiter,
            robots_checker=robots_checker,
        )

        snapshot_pairs: list[tuple[ExtractionResult, ExtractionResult]] = []
        raw_html_pairs: list[tuple[str, str]] = []
        snapshot_rows: list[SnapshotRow] = []
        snapshot_audit_payloads: list[dict[str, Any]] = []
        baseline_updates: list[tuple[str, str]] = []

        snapshot_langs: dict[str, str] = {}
        low_content_urls: list[str] = []
        bot_wall_urls: list[str] = []
        robots_blocked_urls: list[str] = []
        ingest_errors: list[dict[str, str]] = []
        valid_t0_without_t1_count = 0

        for canonical_url in urls:
            pasted_entry = normalized_pasted.get(canonical_url, {})
            pasted_t0 = pasted_entry.get("t0")
            pasted_t1 = pasted_entry.get("t_minus_1")

            ext_t0: ExtractionResult
            t0_source: str
            t0_http_status: int | None
            t0_robots_allowed: bool | None
            t0_scrubbed_raw: str
            t0_pii_counts: dict[str, int]

            if pasted_t0 is not None:
                raw_ext_t0 = _extract_pasted_blocks(pasted_t0, canonical_url)
                ext_t0, t0_pii_counts = scrub_extraction_result(raw_ext_t0)
                t0_scrubbed_raw = scrub_text(pasted_t0).text
                t0_source = "pasted"
                t0_http_status = None
                t0_robots_allowed = None
            else:
                try:
                    resolve_and_validate_url(canonical_url, resolver=adapted_resolver)
                except UrlGuardError as exc:
                    ingest_errors.append(
                        {
                            "url": _sanitize_error_text(canonical_url),
                            "code": "SSRF_BLOCKED",
                            "message": _sanitize_error_text(exc.message),
                        }
                    )
                    continue

                robots_decision = await robots_checker.can_fetch(canonical_url)
                append_audit(
                    repo,
                    run_id,
                    "robots_checked",
                    "system",
                    {
                        "url": _sanitize_error_text(canonical_url),
                        "robots_url": _sanitize_error_text(robots_decision.robots_url),
                        "allowed": robots_decision.allowed,
                        "status_code": robots_decision.status_code,
                        "cached": robots_decision.cached,
                    },
                )
                if not robots_decision.allowed:
                    robots_blocked_urls.append(canonical_url)
                    ingest_errors.append(
                        {
                            "url": _sanitize_error_text(canonical_url),
                            "code": "ROBOTS_DISALLOWED",
                            "message": (
                                "This site's robots.txt does not allow automated access to this "
                                "page. You can paste the page text instead."
                            ),
                        }
                    )
                    continue

                try:
                    fetch_res = await fetcher.fetch(canonical_url)
                except FetchError as exc:
                    if exc.code == "BOT_WALL":
                        bot_wall_urls.append(canonical_url)
                    elif exc.code == "ROBOTS_DISALLOWED":
                        robots_blocked_urls.append(canonical_url)
                    ingest_errors.append(
                        {
                            "url": _sanitize_error_text(canonical_url),
                            "code": exc.code,
                            "message": _sanitize_error_text(exc.message),
                        }
                    )
                    continue

                raw_ext_t0 = extract_blocks(fetch_res.text, canonical_url)
                ext_t0, t0_pii_counts = scrub_extraction_result(raw_ext_t0)
                t0_scrubbed_raw = scrub_text(fetch_res.text).text
                t0_source = "live_fetch"
                t0_http_status = fetch_res.status_code
                t0_robots_allowed = True

            t0_clean_text = "\n".join(b.text for b in ext_t0.blocks)
            t0_row = SnapshotRow(
                run_id=run_id,
                url=canonical_url,
                role="t0",
                source=t0_source,
                fetched_at=utcnow(),
                http_status=t0_http_status,
                robots_allowed=t0_robots_allowed,
                raw_sha256=_sha256_text(t0_scrubbed_raw),
                text_sha256=_sha256_text(t0_clean_text),
                blocks_json=json.dumps(
                    [b.model_dump(mode="json") for b in ext_t0.blocks],
                    ensure_ascii=False,
                ),
                pii_redactions_json=json.dumps(t0_pii_counts, ensure_ascii=False),
            )
            snapshot_rows.append(t0_row)
            if t0_pii_counts.get("total", 0) > 0:
                append_audit(
                    repo,
                    run_id,
                    "pii_redacted",
                    "system",
                    {
                        "url": canonical_url,
                        "role": "t0",
                        **t0_pii_counts,
                    },
                )
            snapshot_audit_payloads.append(
                {
                    "snapshot_id": t0_row.id,
                    "url": t0_row.url,
                    "role": t0_row.role,
                    "source": t0_row.source,
                    "raw_sha256": t0_row.raw_sha256,
                    "text_sha256": t0_row.text_sha256,
                    "block_count": len(ext_t0.blocks),
                    "low_content": ext_t0.low_content,
                    "lang": ext_t0.lang,
                }
            )
            if ext_t0.lang:
                snapshot_langs[canonical_url] = ext_t0.lang

            if t0_source == "live_fetch" and ext_t0.low_content:
                low_content_urls.append(canonical_url)
                ingest_errors.append(
                    {
                        "url": _sanitize_error_text(canonical_url),
                        "code": "LOW_CONTENT",
                        "message": (
                            "This page renders with JavaScript. Open it in your browser, "
                            "select all, and paste the text instead."
                        ),
                    }
                )
                continue

            baseline_updates.append((canonical_url, t0_row.id))

            # T-1 baseline acquisition (pasted T-1 takes precedence over stored baseline)
            ext_t1: ExtractionResult | None = None
            t1_scrubbed_raw = ""
            if pasted_t1 is not None:
                raw_ext_t1 = _extract_pasted_blocks(pasted_t1, canonical_url)
                ext_t1, t1_pii_counts = scrub_extraction_result(raw_ext_t1)
                t1_scrubbed_raw = scrub_text(pasted_t1).text
                t1_clean_text = "\n".join(b.text for b in ext_t1.blocks)
                t1_row = SnapshotRow(
                    run_id=run_id,
                    url=canonical_url,
                    role="t_minus_1",
                    source="pasted",
                    fetched_at=utcnow(),
                    http_status=None,
                    robots_allowed=None,
                    raw_sha256=_sha256_text(t1_scrubbed_raw),
                    text_sha256=_sha256_text(t1_clean_text),
                    blocks_json=json.dumps(
                        [b.model_dump(mode="json") for b in ext_t1.blocks],
                        ensure_ascii=False,
                    ),
                    pii_redactions_json=json.dumps(t1_pii_counts, ensure_ascii=False),
                )
                snapshot_rows.append(t1_row)
                if t1_pii_counts.get("total", 0) > 0:
                    append_audit(
                        repo,
                        run_id,
                        "pii_redacted",
                        "system",
                        {
                            "url": canonical_url,
                            "role": "t_minus_1",
                            **t1_pii_counts,
                        },
                    )
                snapshot_audit_payloads.append(
                    {
                        "snapshot_id": t1_row.id,
                        "url": t1_row.url,
                        "role": t1_row.role,
                        "source": t1_row.source,
                        "raw_sha256": t1_row.raw_sha256,
                        "text_sha256": t1_row.text_sha256,
                        "block_count": len(ext_t1.blocks),
                        "low_content": ext_t1.low_content,
                        "lang": ext_t1.lang,
                    }
                )
                if canonical_url not in snapshot_langs and ext_t1.lang:
                    snapshot_langs[canonical_url] = ext_t1.lang
            else:
                url_hash = _sha256_text(canonical_url)
                baseline = repo.get_baseline(url_hash)
                if baseline is not None and _ensure_utc(baseline.expires_at) > utcnow():
                    baseline_snap = repo.get_snapshot(baseline.snapshot_id)
                    if baseline_snap is not None:
                        ext_t1 = _reconstruct_extraction_result(baseline_snap)
                        t1_scrubbed_raw = "\n".join(b.text for b in ext_t1.blocks)
                        t1_row = SnapshotRow(
                            run_id=run_id,
                            url=canonical_url,
                            role="t_minus_1",
                            source="stored_baseline",
                            fetched_at=baseline_snap.fetched_at,
                            http_status=baseline_snap.http_status,
                            robots_allowed=baseline_snap.robots_allowed,
                            raw_sha256=baseline_snap.raw_sha256,
                            text_sha256=baseline_snap.text_sha256,
                            blocks_json=baseline_snap.blocks_json,
                            pii_redactions_json=baseline_snap.pii_redactions_json,
                        )
                        snapshot_rows.append(t1_row)
                        snapshot_audit_payloads.append(
                            {
                                "snapshot_id": t1_row.id,
                                "url": t1_row.url,
                                "role": t1_row.role,
                                "source": t1_row.source,
                                "raw_sha256": t1_row.raw_sha256,
                                "text_sha256": t1_row.text_sha256,
                                "block_count": len(ext_t1.blocks),
                                "low_content": ext_t1.low_content,
                                "lang": ext_t1.lang,
                            }
                        )

            if ext_t1 is not None:
                snapshot_pairs.append((ext_t1, ext_t0))
                raw_html_pairs.append((t1_scrubbed_raw, t0_scrubbed_raw))
            else:
                valid_t0_without_t1_count += 1

        repo.add_snapshots(snapshot_rows)
        for snap_payload in snapshot_audit_payloads:
            append_audit(
                repo,
                run_id,
                "snapshot_captured",
                "system",
                snap_payload,
            )

        now_ts = utcnow()
        baseline_ttl = now_ts + timedelta(days=app_settings.run_ttl_days)
        for b_url, b_snap_id in baseline_updates:
            repo.upsert_baseline(
                BaselineRow(
                    url_hash=_sha256_text(b_url),
                    url=b_url,
                    snapshot_id=b_snap_id,
                    created_at=now_ts,
                    expires_at=baseline_ttl,
                )
            )

        non_english_langs = {
            u: lang
            for u, lang in snapshot_langs.items()
            if lang.split("-")[0].split("_")[0].casefold() not in {"en", "fr"}
        }
        live_meta: dict[str, Any] = {
            "snapshot_langs": snapshot_langs,
            "non_english_langs": non_english_langs,
            "low_content_urls": low_content_urls,
            "bot_wall_urls": bot_wall_urls,
            "robots_blocked_urls": robots_blocked_urls,
            "ingest_errors": ingest_errors,
        }

        if not snapshot_pairs and valid_t0_without_t1_count > 0:
            repo.update_run_diff_meta(run_id, live_meta)
            transition(repo, run_id, "baseline_saved")
            return RunState.BASELINE_SAVED

        if not snapshot_pairs:
            repo.update_run_diff_meta(run_id, live_meta)
            summary = "; ".join(f"{err['url']}: {err['message']}" for err in ingest_errors)
            error_msg = _sanitize_error_text(summary or "All target URLs failed during ingestion.")[
                :500
            ]
            transition(repo, run_id, "fail", error_message=error_msg)
            return RunState.FAILED

        transition(repo, run_id, "start_diff")
        diff = run_diff(snapshot_pairs)
        chunk_rows = [
            DiffChunkRow(
                id=chunk.chunk_id,
                run_id=run_id,
                url=chunk.url,
                section_label=chunk.section_label,
                kind=chunk.kind,
                op=chunk.op,
                before_text=chunk.before_text,
                after_text=chunk.after_text,
                score=chunk.score,
                numeric_delta=chunk.numeric_delta,
                keyword_delta=chunk.keyword_delta,
                keywords_added_json=json.dumps(chunk.keywords_added, ensure_ascii=False),
                keywords_removed_json=json.dumps(chunk.keywords_removed, ensure_ascii=False),
                material=chunk.material,
            )
            for chunk in diff.chunks
        ]
        repo.replace_chunks(run_id, chunk_rows)
        append_audit(
            repo,
            run_id,
            "diff_computed",
            "system",
            {
                "raw_changed_blocks": diff.raw_changed_blocks,
                "total_chunks": len(diff.chunks),
                "material_chunks": len(diff.material_chunk_ids),
                "noise_report": diff.noise_report,
                "short_circuit": diff.short_circuit,
            },
        )

        redesign_warning = len(diff.material_chunk_ids) > 40
        promo_chunk_ids = find_promo_chunk_ids(diff.chunks)
        live_meta.update(
            {
                "redesign_warning": redesign_warning,
                "promo_chunk_ids": promo_chunk_ids,
                "raw_changed_blocks": diff.raw_changed_blocks,
                "noise_report": diff.noise_report,
                "threshold": 0.45,
                "short_circuit": diff.short_circuit,
            }
        )

        if diff.short_circuit:
            positioning = FounderPositioning.model_validate_json(run.positioning_json)
            sys_msgs, _, _ = render_classify_messages(positioning, run.competitor_name, [])
            sys_prompt = sys_msgs[0].content
            pos_text = positioning.model_dump_json()
            frugality = compute_frugality(
                sys_prompt,
                pos_text,
                snapshot_pairs,
                raw_html_pairs,
                "",
                short_circuit=True,
            )
            live_meta["frugality"] = frugality.model_dump(mode="json")
            repo.update_run_diff_meta(run_id, live_meta)
            append_audit(
                repo,
                run_id,
                "short_circuit",
                "system",
                {
                    "noise_report": diff.noise_report,
                    "tokens_avoided_clean": frugality.naive_tokens_clean,
                },
            )
            transition(repo, run_id, "no_material_change")
            return RunState.NO_MATERIAL_CHANGE

        repo.update_run_diff_meta(run_id, live_meta)
        refreshed_run = repo.get_run(run_id) or run
        transition(repo, run_id, "material_chunks_found")
        material_chunks = [chunk for chunk in diff.chunks if chunk.material]
        return await _run_classification_stage(
            repo,
            router,
            refreshed_run,
            material_chunks,
            byok=byok,
            replay_path=replay_path,
            diff=diff,
            snapshot_pairs=snapshot_pairs,
            raw_html_pairs=raw_html_pairs,
        )
    except Exception as exc:
        safe_msg = _sanitize_error_text(str(exc)) or type(exc).__name__
        current = repo.get_run(run_id)
        if current is not None and current.state in {
            RunState.CREATED.value,
            RunState.INGESTING.value,
            RunState.DIFFING.value,
            RunState.CLASSIFYING.value,
        }:
            transition(repo, run_id, "fail", error_message=safe_msg[:500])
        return RunState.FAILED


async def execute_ingest_diff_classify(
    repo: RunRepository,
    router: LLMRouter,
    run_id: str,
    *,
    app_settings: Settings,
    byok: ByokConfig | None = None,
    replay_path: Path | None = None,
    pasted_snapshots: dict[str, dict[str, str | None]] | None = None,
    ingest_http_client: httpx.AsyncClient | None = None,
    dns_resolver: Callable[[str, int], Sequence[Any]] | None = None,
) -> RunState:
    """Execute Stages 1-3: ingest snapshots, run deterministic diff, short-circuit or classify."""
    run = repo.get_run(run_id)
    if run is None:
        raise KeyError(f"Run not found: {run_id}")

    transition(repo, run_id, "start_ingest")

    if run.mode == "live":
        return await _execute_live_ingest_diff_classify(
            repo,
            router,
            run,
            app_settings=app_settings,
            byok=byok,
            replay_path=replay_path,
            pasted_snapshots=pasted_snapshots,
            ingest_http_client=ingest_http_client,
            dns_resolver=dns_resolver,
        )

    if not run.scenario_id:
        transition(
            repo,
            run_id,
            "fail",
            error_message="scenario_id is required for demo or replay runs.",
        )
        return RunState.FAILED

    scenario = load_scenario(run.scenario_id)
    snapshot_pairs = load_scenario_snapshots(run.scenario_id)
    scenario_dir = _resolve_scenario_dir(run.scenario_id)

    raw_html_pairs: list[tuple[str, str]] = []
    snapshot_rows: list[SnapshotRow] = []
    snapshot_audit_payloads: list[dict[str, Any]] = []

    for url, (ext_before, ext_after) in zip(scenario.urls, snapshot_pairs, strict=True):
        snap_cfg = scenario.snapshots[url]
        before_html = (scenario_dir / snap_cfg.t_minus_1).read_text(encoding="utf-8")
        after_html = (scenario_dir / snap_cfg.t0).read_text(encoding="utf-8")
        raw_html_pairs.append((before_html, after_html))

        for role, raw_html, ext, captured_at in (
            ("t_minus_1", before_html, ext_before, snap_cfg.t_minus_1_captured_at),
            ("t0", after_html, ext_after, snap_cfg.t0_captured_at),
        ):
            clean_text = "\n".join(b.text for b in ext.blocks)
            row = SnapshotRow(
                run_id=run_id,
                url=url,
                role=role,
                source="demo_fixture",
                fetched_at=_parse_iso_dt(captured_at),
                http_status=None,
                robots_allowed=None,
                raw_sha256=_sha256_text(raw_html),
                text_sha256=_sha256_text(clean_text),
                blocks_json=json.dumps(
                    [b.model_dump(mode="json") for b in ext.blocks],
                    ensure_ascii=False,
                ),
                pii_redactions_json="{}",
            )
            snapshot_rows.append(row)
            snapshot_audit_payloads.append(
                {
                    "snapshot_id": row.id,
                    "url": row.url,
                    "role": row.role,
                    "source": row.source,
                    "raw_sha256": row.raw_sha256,
                    "text_sha256": row.text_sha256,
                    "block_count": len(ext.blocks),
                    "low_content": ext.low_content,
                }
            )

    repo.add_snapshots(snapshot_rows)
    for snap_payload in snapshot_audit_payloads:
        append_audit(
            repo,
            run_id,
            "snapshot_captured",
            "system",
            snap_payload,
        )

    transition(repo, run_id, "start_diff")
    diff = run_diff(snapshot_pairs)
    chunk_rows = [
        DiffChunkRow(
            id=chunk.chunk_id,
            run_id=run_id,
            url=chunk.url,
            section_label=chunk.section_label,
            kind=chunk.kind,
            op=chunk.op,
            before_text=chunk.before_text,
            after_text=chunk.after_text,
            score=chunk.score,
            numeric_delta=chunk.numeric_delta,
            keyword_delta=chunk.keyword_delta,
            keywords_added_json=json.dumps(chunk.keywords_added, ensure_ascii=False),
            keywords_removed_json=json.dumps(chunk.keywords_removed, ensure_ascii=False),
            material=chunk.material,
        )
        for chunk in diff.chunks
    ]
    repo.replace_chunks(run_id, chunk_rows)
    append_audit(
        repo,
        run_id,
        "diff_computed",
        "system",
        {
            "raw_changed_blocks": diff.raw_changed_blocks,
            "total_chunks": len(diff.chunks),
            "material_chunks": len(diff.material_chunk_ids),
            "noise_report": diff.noise_report,
            "short_circuit": diff.short_circuit,
        },
    )

    if diff.short_circuit:
        positioning = FounderPositioning.model_validate_json(run.positioning_json)
        sys_msgs, _, _ = render_classify_messages(positioning, run.competitor_name, [])
        sys_prompt = sys_msgs[0].content
        pos_text = positioning.model_dump_json()
        frugality = compute_frugality(
            sys_prompt,
            pos_text,
            snapshot_pairs,
            raw_html_pairs,
            "",
            short_circuit=True,
        )
        repo.update_run_diff_meta(
            run_id,
            {
                "raw_changed_blocks": diff.raw_changed_blocks,
                "noise_report": diff.noise_report,
                "threshold": 0.45,
                "short_circuit": True,
                "frugality": frugality.model_dump(mode="json"),
            },
        )
        append_audit(
            repo,
            run_id,
            "short_circuit",
            "system",
            {
                "noise_report": diff.noise_report,
                "tokens_avoided_clean": frugality.naive_tokens_clean,
            },
        )
        transition(repo, run_id, "no_material_change")
        return RunState.NO_MATERIAL_CHANGE

    transition(repo, run_id, "material_chunks_found")
    material_chunks = [chunk for chunk in diff.chunks if chunk.material]
    return await _run_classification_stage(
        repo,
        router,
        run,
        material_chunks,
        byok=byok,
        replay_path=replay_path,
        diff=diff,
        snapshot_pairs=snapshot_pairs,
        raw_html_pairs=raw_html_pairs,
    )


async def execute_retry_classification(
    repo: RunRepository,
    router: LLMRouter,
    run_id: str,
    *,
    app_settings: Settings,
    byok: ByokConfig | None = None,
) -> RunState:
    """Retry Call 1 classification from LLM_UNAVAILABLE using persisted material DiffChunks."""
    del app_settings
    transition(repo, run_id, "retry_classification")
    run = repo.get_run(run_id)
    if run is None:
        raise KeyError(f"Run not found: {run_id}")
    material_chunks = [_row_to_diff_chunk(row) for row in repo.list_chunks(run_id) if row.material]
    return await _run_classification_stage(
        repo,
        router,
        run,
        material_chunks,
        byok=byok,
    )


async def execute_synthesis(
    repo: RunRepository,
    router: LLMRouter,
    run_id: str,
    *,
    app_settings: Settings,
    byok: ByokConfig | None = None,
) -> RunState:
    """Execute Stage 5 synthesis strictly from SQLite decisions after DECISIONS_SUBMITTED."""
    del app_settings
    run = require_state(repo, run_id, {RunState.DECISIONS_SUBMITTED}, "synthesize")
    decisions = repo.list_decisions(run_id)
    signals = repo.list_signals(run_id)
    signals_by_id = {sig.id: sig for sig in signals}

    threat_decisions = [
        dec
        for dec in decisions
        if dec.verdict == Verdict.material_threat.value and dec.signal_id in signals_by_id
    ]
    if not threat_decisions:
        transition(repo, run_id, "no_material_threats")
        append_audit(
            repo,
            run_id,
            "synthesis_completed",
            "system",
            {
                "approved_signals": 0,
                "battlecard_count": 0,
                "copy_count": 0,
                "outcome": "completed_no_action",
            },
        )
        return RunState.COMPLETED_NO_ACTION

    transition(repo, run_id, "start_synthesis")
    positioning = FounderPositioning.model_validate_json(run.positioning_json)

    approved_all: list[ApprovedSignalInput] = []
    for dec in threat_decisions:
        sig = signals_by_id[dec.signal_id]
        llm_data = _load_json_dict(sig.llm_json)
        raw_ct = dec.override_change_type or llm_data.get("change_type")
        effective_ct = (
            ChangeType(str(raw_ct)) if raw_ct is not None else ChangeType.messaging_reframe
        )
        effective_sev = _to_severity(dec.override_severity or llm_data.get("severity_estimate"))
        before_quote = str(llm_data.get("before_quote", ""))
        after_quote = str(llm_data.get("after_quote", ""))
        headline = str(llm_data.get("headline") or f"Competitor change in {sig.section_label}")
        if dec.stance is None:
            raise ValueError(f"Approved threat signal {sig.id} is missing founder stance")

        approved_all.append(
            ApprovedSignalInput(
                signal_id=sig.id,
                headline=headline,
                effective_change_type=effective_ct,
                effective_severity=effective_sev,
                before_quote=before_quote,
                after_quote=after_quote,
                source_url=sig.source_url,
                section_label=sig.section_label,
                verification=(
                    _to_verification_status(sig.before_verification),
                    _to_verification_status(sig.after_verification),
                ),
                stance=Stance(dec.stance),
                rationale=dec.rationale or "",
            )
        )

    base_msgs, _, _ = render_synthesize_messages(positioning, run.competitor_name, [])
    base_tokens = estimate_messages_tokens(base_msgs)
    approved, overflow_approved = pack_signals_for_synthesis(approved_all, base_tokens)
    messages, prompt_version, prompt_sha256 = render_synthesize_messages(
        positioning,
        run.competitor_name,
        approved,
    )

    out, generator, attempts, provider_id, model = await router.call_synthesize_with_fallback(
        messages,
        RunContext(
            mode=_to_run_mode(run.mode),
            byok=byok,
            chaos_enabled=run.chaos_enabled,
            scenario_id=run.scenario_id,
        ),
        approved,
        positioning,
        run.competitor_name,
        max_output_tokens=CALL2_MAX_OUTPUT_TOKENS,
        prompt_version=prompt_version,
        prompt_sha256=prompt_sha256,
    )

    _persist_llm_attempts(repo, run_id, 2, attempts)

    val_res = validate_synthesis(
        out,
        approved,
        positioning,
        run.competitor_name,
        generator=generator,
    )
    if val_res.needs_repair and generator == "llm":
        fallback_out = synthesize_from_templates(approved, positioning, run.competitor_name)
        repaired_out = merge_missing_entries_with_fallback(out, fallback_out, approved)
        val_res = validate_synthesis(
            repaired_out,
            approved,
            positioning,
            run.competitor_name,
            generator=generator,
        )

    draft_rows: list[DraftRow] = []
    for bc_item in val_res.battlecard:
        draft_rows.append(
            DraftRow(
                run_id=run_id,
                signal_id=bc_item.entry.signal_id,
                kind="battlecard",
                content_json=bc_item.model_dump_json(),
                flags_json=json.dumps(
                    [flag.model_dump(mode="json") for flag in bc_item.flags],
                    ensure_ascii=False,
                ),
                review_status="pending",
                generator=bc_item.generator,
            )
        )
    for copy_item in val_res.copy_suggestions:
        draft_rows.append(
            DraftRow(
                run_id=run_id,
                signal_id=copy_item.suggestion.signal_id,
                kind="copy",
                content_json=copy_item.model_dump_json(),
                flags_json=json.dumps(
                    [flag.model_dump(mode="json") for flag in copy_item.flags],
                    ensure_ascii=False,
                ),
                review_status="pending",
                generator=copy_item.generator,
            )
        )
    repo.replace_drafts(run_id, draft_rows)

    diff_meta = _load_json_dict(run.diff_meta_json)
    diff_meta["founder_to_confirm"] = val_res.founder_to_confirm
    repo.update_run_diff_meta(run_id, diff_meta)

    if generator == "template_fallback":
        append_audit(
            repo,
            run_id,
            "template_fallback_used",
            "system",
            {
                "provider": provider_id,
                "model": model,
                "approved_signals": len(approved),
            },
        )

    append_audit(
        repo,
        run_id,
        "synthesis_completed",
        "system",
        {
            "approved_signals": len(approved),
            "overflow_signals": len(overflow_approved),
            "generator": generator,
            "provider": provider_id,
            "model": model,
            "battlecard_count": len(val_res.battlecard),
            "copy_count": len(val_res.copy_suggestions),
            "founder_to_confirm_count": len(val_res.founder_to_confirm),
        },
    )
    transition(repo, run_id, "synthesis_completed")
    return RunState.AWAITING_DRAFT_REVIEW
