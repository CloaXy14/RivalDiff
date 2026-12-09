"""SQLModel ORM tables and deterministic ID/timestamp helpers for RivalDiff."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime

from sqlmodel import Field, SQLModel

_CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def generate_ulid() -> str:
    """Generate a 26-character Crockford Base32 ULID using millisecond time and os.urandom."""
    timestamp_ms = (time.time_ns() // 1_000_000) & ((1 << 48) - 1)
    randomness = int.from_bytes(os.urandom(10), "big")
    value = (timestamp_ms << 80) | randomness
    chars = [_CROCKFORD_ALPHABET[(value >> (5 * shift)) & 0x1F] for shift in range(25, -1, -1)]
    return "".join(chars)


def utcnow() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(UTC)


class RunRow(SQLModel, table=True):
    """Persisted competitor monitoring run and state machine record."""

    __tablename__ = "runs"

    id: str = Field(default_factory=generate_ulid, primary_key=True)
    mode: str
    scenario_id: str | None = None
    state: str = "CREATED"
    positioning_json: str
    competitor_name: str
    urls_json: str
    baseline_source: str = "stored"
    chaos_enabled: bool = False
    diff_meta_json: str = "{}"
    error_message: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime


class SnapshotRow(SQLModel, table=True):
    """Persisted T-1 or T0 webpage snapshot with PII-scrubbed blocks."""

    __tablename__ = "snapshots"

    id: str = Field(default_factory=generate_ulid, primary_key=True)
    run_id: str = Field(index=True)
    url: str
    role: str
    source: str
    fetched_at: datetime = Field(default_factory=utcnow)
    http_status: int | None = None
    robots_allowed: bool | None = None
    raw_sha256: str
    text_sha256: str
    blocks_json: str
    pii_redactions_json: str = "{}"


class BaselineRow(SQLModel, table=True):
    """Stored T-1 baseline pointer keyed by URL hash for live monitoring runs."""

    __tablename__ = "baselines"

    url_hash: str = Field(primary_key=True)
    url: str
    snapshot_id: str
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime


class DiffChunkRow(SQLModel, table=True):
    """Persisted deterministic diff chunk produced between T-1 and T0 snapshots."""

    __tablename__ = "diff_chunks"

    pk: int | None = Field(default=None, primary_key=True)
    id: str
    run_id: str = Field(index=True)
    url: str
    section_label: str
    kind: str
    op: str
    before_text: str
    after_text: str
    score: float
    numeric_delta: bool
    keyword_delta: bool
    keywords_added_json: str = "[]"
    keywords_removed_json: str = "[]"
    material: bool


class SignalRow(SQLModel, table=True):
    """Persisted AI or founder-promoted signal with deterministic verification metadata."""

    __tablename__ = "signals"

    pk: int | None = Field(default=None, primary_key=True)
    id: str
    run_id: str = Field(index=True)
    llm_json: str
    source_url: str
    section_label: str
    before_verification: str
    after_verification: str
    grounded: bool
    evidence_strength: float
    evidence_label: str
    overconfident: bool = False
    provider: str
    model: str
    replayed: bool = False
    founder_created: bool = False
    chunk_ids_json: str = "[]"


class DecisionRow(SQLModel, table=True):
    """Persisted founder blind gut read and final gate decision for a signal."""

    __tablename__ = "decisions"

    pk: int | None = Field(default=None, primary_key=True)
    run_id: str = Field(index=True)
    signal_id: str = Field(index=True)
    gut_verdict: str | None = None
    gut_skipped: bool = False
    gut_at: datetime | None = None
    verdict: str | None = None
    stance: str | None = None
    rationale: str | None = None
    override_change_type: str | None = None
    override_severity: str | None = None
    manually_verified_quote: bool = False
    time_on_signal_ms: int = 0
    decided_at: datetime | None = None


class DraftRow(SQLModel, table=True):
    """Persisted battlecard or copy suggestion draft awaiting founder review."""

    __tablename__ = "drafts"

    id: str = Field(default_factory=generate_ulid, primary_key=True)
    run_id: str = Field(index=True)
    signal_id: str
    kind: str
    content_json: str
    flags_json: str = "[]"
    review_status: str = "pending"
    edited_text: str | None = None
    reviewed_at: datetime | None = None
    generator: str = "llm"


class LLMCallRow(SQLModel, table=True):
    """Persisted per-attempt LLM telemetry record (always €0.00 free tier)."""

    __tablename__ = "llm_calls"

    id: int | None = Field(default=None, primary_key=True)
    run_id: str = Field(index=True)
    call_no: int
    attempt: int
    provider: str
    model: str
    tier: str
    status: str
    http_status: int | None = None
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    tokens_source: str = "provider"
    fallback_reason: str | None = None
    prompt_version: str = ""
    prompt_sha256: str = ""
    byok: bool = False
    chaos_injected: bool = False
    replayed: bool = False


class AuditEventRow(SQLModel, table=True):
    """Append-only hash-chained audit event row for a run."""

    __tablename__ = "audit_events"

    id: int | None = Field(default=None, primary_key=True)
    run_id: str = Field(index=True)
    seq: int
    ts: datetime = Field(default_factory=utcnow)
    type: str
    actor: str
    payload_json: str
    prev_hash: str
    hash: str
