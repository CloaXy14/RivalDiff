"""SQLite repository layer for RivalDiff runs, artifacts, decisions, and audit events."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, col, create_engine, delete, select

from app.db.models import (
    AuditEventRow,
    BaselineRow,
    DecisionRow,
    DiffChunkRow,
    DraftRow,
    LLMCallRow,
    RunRow,
    SignalRow,
    SnapshotRow,
    utcnow,
)

_CHILD_TABLES: tuple[tuple[type[SQLModel], Any], ...] = (
    (SnapshotRow, SnapshotRow.run_id),
    (DiffChunkRow, DiffChunkRow.run_id),
    (SignalRow, SignalRow.run_id),
    (DecisionRow, DecisionRow.run_id),
    (DraftRow, DraftRow.run_id),
    (LLMCallRow, LLMCallRow.run_id),
    (AuditEventRow, AuditEventRow.run_id),
)


def create_db_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy/SQLModel engine with SQLite thread-safety settings."""
    if database_url.startswith("sqlite"):
        return create_engine(database_url, connect_args={"check_same_thread": False})
    return create_engine(database_url)


class RunRepository:
    """Data access repository encapsulating all SQLite reads and writes."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def create_tables(self) -> None:
        """Create all SQLModel tables if they do not exist."""
        SQLModel.metadata.create_all(self.engine)

    def _delete_run_children(self, session: Session, run_ids: Sequence[str]) -> None:
        if not run_ids:
            return
        ids = list(run_ids)
        for model, run_id_col in _CHILD_TABLES:
            session.exec(delete(model).where(col(run_id_col).in_(ids)))

    def purge_expired(self, now: datetime | None = None) -> int:
        """Delete expired runs (and their child rows) as well as expired baselines."""
        cutoff = now or utcnow()
        with Session(self.engine) as session:
            expired_ids = list(
                session.exec(select(RunRow.id).where(RunRow.expires_at < cutoff)).all()
            )
            if expired_ids:
                self._delete_run_children(session, expired_ids)
                session.exec(delete(RunRow).where(col(RunRow.id).in_(expired_ids)))
            session.exec(delete(BaselineRow).where(col(BaselineRow.expires_at) < cutoff))
            session.commit()
            return len(expired_ids)

    def create_run(self, row: RunRow) -> RunRow:
        """Insert a new run row and return the persisted instance."""
        with Session(self.engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def get_run(self, run_id: str) -> RunRow | None:
        """Fetch a run by ID or return None."""
        with Session(self.engine) as session:
            return session.get(RunRow, run_id)

    def set_run_state(
        self,
        run_id: str,
        new_state: str,
        error_message: str | None = None,
    ) -> RunRow:
        """Update a run's state, updated_at timestamp, and optional error message."""
        with Session(self.engine) as session:
            row = session.get(RunRow, run_id)
            if row is None:
                raise ValueError(f"Run not found: {run_id}")
            row.state = new_state
            row.error_message = error_message
            row.updated_at = utcnow()
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def update_run_diff_meta(self, run_id: str, diff_meta: dict[str, Any]) -> None:
        """Persist serialized diff metadata on the run record."""
        with Session(self.engine) as session:
            row = session.get(RunRow, run_id)
            if row is None:
                raise ValueError(f"Run not found: {run_id}")
            row.diff_meta_json = json.dumps(diff_meta, ensure_ascii=False)
            row.updated_at = utcnow()
            session.add(row)
            session.commit()

    def delete_run(self, run_id: str) -> bool:
        """Delete a run and all associated child rows. Returns False if not found."""
        with Session(self.engine) as session:
            row = session.get(RunRow, run_id)
            if row is None:
                return False
            self._delete_run_children(session, [run_id])
            session.delete(row)
            session.commit()
            return True

    def add_snapshots(self, rows: Sequence[SnapshotRow]) -> None:
        """Insert snapshot rows for a run."""
        if not rows:
            return
        with Session(self.engine) as session:
            session.add_all(list(rows))
            session.commit()

    def list_snapshots(self, run_id: str) -> list[SnapshotRow]:
        """Return all snapshots for a run ordered by fetch time and ID."""
        with Session(self.engine) as session:
            stmt = (
                select(SnapshotRow)
                .where(SnapshotRow.run_id == run_id)
                .order_by(col(SnapshotRow.fetched_at), col(SnapshotRow.id))
            )
            return list(session.exec(stmt).all())

    def get_snapshot(self, snapshot_id: str) -> SnapshotRow | None:
        """Fetch a snapshot by ID or return None."""
        with Session(self.engine) as session:
            return session.get(SnapshotRow, snapshot_id)

    def get_baseline(self, url_hash: str) -> BaselineRow | None:
        """Fetch a baseline pointer by canonical URL SHA-256 hash or return None."""
        with Session(self.engine) as session:
            return session.get(BaselineRow, url_hash)

    def upsert_baseline(self, row: BaselineRow) -> BaselineRow:
        """Insert or update a baseline pointer keyed by url_hash."""
        with Session(self.engine) as session:
            existing = session.get(BaselineRow, row.url_hash)
            if existing is None:
                session.add(row)
                session.commit()
                session.refresh(row)
                return row
            existing.url = row.url
            existing.snapshot_id = row.snapshot_id
            existing.created_at = row.created_at
            existing.expires_at = row.expires_at
            session.add(existing)
            session.commit()
            session.refresh(existing)
            return existing

    def replace_chunks(self, run_id: str, rows: Sequence[DiffChunkRow]) -> None:
        """Replace all diff chunks for a run."""
        with Session(self.engine) as session:
            session.exec(delete(DiffChunkRow).where(col(DiffChunkRow.run_id) == run_id))
            if rows:
                session.add_all(list(rows))
            session.commit()

    def list_chunks(self, run_id: str) -> list[DiffChunkRow]:
        """Return all diff chunks for a run in insertion order."""
        with Session(self.engine) as session:
            stmt = (
                select(DiffChunkRow)
                .where(DiffChunkRow.run_id == run_id)
                .order_by(col(DiffChunkRow.pk))
            )
            return list(session.exec(stmt).all())

    def get_chunk(self, run_id: str, chunk_id: str) -> DiffChunkRow | None:
        """Fetch a single diff chunk by run_id and chunk_id."""
        with Session(self.engine) as session:
            stmt = select(DiffChunkRow).where(
                DiffChunkRow.run_id == run_id,
                DiffChunkRow.id == chunk_id,
            )
            return session.exec(stmt).first()

    def replace_signals(self, run_id: str, rows: Sequence[SignalRow]) -> None:
        """Replace all signals for a run."""
        with Session(self.engine) as session:
            session.exec(delete(SignalRow).where(col(SignalRow.run_id) == run_id))
            if rows:
                session.add_all(list(rows))
            session.commit()

    def add_signal(self, row: SignalRow) -> SignalRow:
        """Insert a single signal (e.g., founder-promoted manual signal)."""
        with Session(self.engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def list_signals(self, run_id: str) -> list[SignalRow]:
        """Return all signals for a run in insertion order."""
        with Session(self.engine) as session:
            stmt = select(SignalRow).where(SignalRow.run_id == run_id).order_by(col(SignalRow.pk))
            return list(session.exec(stmt).all())

    def get_signal(self, run_id: str, signal_id: str) -> SignalRow | None:
        """Fetch a single signal by run_id and signal_id."""
        with Session(self.engine) as session:
            stmt = select(SignalRow).where(
                SignalRow.run_id == run_id,
                SignalRow.id == signal_id,
            )
            return session.exec(stmt).first()

    def upsert_gut(
        self,
        run_id: str,
        signal_id: str,
        gut_verdict: str | None,
        gut_skipped: bool,
        gut_at: datetime,
    ) -> DecisionRow:
        """Insert or update the founder's blind Step A gut verdict for a signal."""
        with Session(self.engine) as session:
            stmt = select(DecisionRow).where(
                DecisionRow.run_id == run_id,
                DecisionRow.signal_id == signal_id,
            )
            row = session.exec(stmt).first()
            if row is None:
                row = DecisionRow(
                    run_id=run_id,
                    signal_id=signal_id,
                    gut_verdict=gut_verdict,
                    gut_skipped=gut_skipped,
                    gut_at=gut_at,
                )
            else:
                row.gut_verdict = gut_verdict
                row.gut_skipped = gut_skipped
                row.gut_at = gut_at
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def upsert_decision(
        self,
        run_id: str,
        signal_id: str,
        verdict: str,
        stance: str | None,
        rationale: str,
        override_change_type: str | None,
        override_severity: str | None,
        manually_verified_quote: bool,
        time_on_signal_ms: int,
        decided_at: datetime,
    ) -> DecisionRow:
        """Insert or update the founder's final Step C decision for a signal."""
        with Session(self.engine) as session:
            stmt = select(DecisionRow).where(
                DecisionRow.run_id == run_id,
                DecisionRow.signal_id == signal_id,
            )
            row = session.exec(stmt).first()
            if row is None:
                row = DecisionRow(
                    run_id=run_id,
                    signal_id=signal_id,
                    verdict=verdict,
                    stance=stance,
                    rationale=rationale,
                    override_change_type=override_change_type,
                    override_severity=override_severity,
                    manually_verified_quote=manually_verified_quote,
                    time_on_signal_ms=time_on_signal_ms,
                    decided_at=decided_at,
                )
            else:
                row.verdict = verdict
                row.stance = stance
                row.rationale = rationale
                row.override_change_type = override_change_type
                row.override_severity = override_severity
                row.manually_verified_quote = manually_verified_quote
                row.time_on_signal_ms = time_on_signal_ms
                row.decided_at = decided_at
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def get_decision(self, run_id: str, signal_id: str) -> DecisionRow | None:
        """Fetch a decision row for a specific signal within a run."""
        with Session(self.engine) as session:
            stmt = select(DecisionRow).where(
                DecisionRow.run_id == run_id,
                DecisionRow.signal_id == signal_id,
            )
            return session.exec(stmt).first()

    def list_decisions(self, run_id: str) -> list[DecisionRow]:
        """Return all decision rows for a run in insertion order."""
        with Session(self.engine) as session:
            stmt = (
                select(DecisionRow)
                .where(DecisionRow.run_id == run_id)
                .order_by(col(DecisionRow.pk))
            )
            return list(session.exec(stmt).all())

    def replace_drafts(self, run_id: str, rows: Sequence[DraftRow]) -> None:
        """Replace all battlecard and copy drafts for a run."""
        with Session(self.engine) as session:
            session.exec(delete(DraftRow).where(col(DraftRow.run_id) == run_id))
            if rows:
                session.add_all(list(rows))
            session.commit()

    def list_drafts(self, run_id: str) -> list[DraftRow]:
        """Return all draft rows for a run ordered by ID."""
        with Session(self.engine) as session:
            stmt = select(DraftRow).where(DraftRow.run_id == run_id).order_by(col(DraftRow.id))
            return list(session.exec(stmt).all())

    def get_draft(self, run_id: str, draft_id: str) -> DraftRow | None:
        """Fetch a single draft by run_id and draft_id."""
        with Session(self.engine) as session:
            stmt = select(DraftRow).where(
                DraftRow.run_id == run_id,
                DraftRow.id == draft_id,
            )
            return session.exec(stmt).first()

    def update_draft_review(
        self,
        run_id: str,
        draft_id: str,
        review_status: str,
        edited_text: str | None,
        reviewed_at: datetime,
    ) -> DraftRow | None:
        """Update review status and optional edited text for a draft."""
        with Session(self.engine) as session:
            stmt = select(DraftRow).where(
                DraftRow.run_id == run_id,
                DraftRow.id == draft_id,
            )
            row = session.exec(stmt).first()
            if row is None:
                return None
            row.review_status = review_status
            row.edited_text = edited_text
            row.reviewed_at = reviewed_at
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def add_llm_calls(self, rows: Sequence[LLMCallRow]) -> None:
        """Insert one or more LLM call attempt telemetry rows."""
        if not rows:
            return
        with Session(self.engine) as session:
            session.add_all(list(rows))
            session.commit()

    def list_llm_calls(self, run_id: str) -> list[LLMCallRow]:
        """Return all LLM call attempt records for a run ordered by row ID."""
        with Session(self.engine) as session:
            stmt = (
                select(LLMCallRow).where(LLMCallRow.run_id == run_id).order_by(col(LLMCallRow.id))
            )
            return list(session.exec(stmt).all())

    def get_last_audit_event(self, run_id: str) -> AuditEventRow | None:
        """Return the latest audit event row (highest seq) for a run."""
        with Session(self.engine) as session:
            stmt = (
                select(AuditEventRow)
                .where(AuditEventRow.run_id == run_id)
                .order_by(col(AuditEventRow.seq).desc())
            )
            return session.exec(stmt).first()

    def append_audit_event(self, row: AuditEventRow) -> AuditEventRow:
        """Append a single audit event row and return the persisted instance."""
        with Session(self.engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def list_audit_events(self, run_id: str) -> list[AuditEventRow]:
        """Return all audit events for a run in sequence order."""
        with Session(self.engine) as session:
            stmt = (
                select(AuditEventRow)
                .where(AuditEventRow.run_id == run_id)
                .order_by(col(AuditEventRow.seq))
            )
            return list(session.exec(stmt).all())
