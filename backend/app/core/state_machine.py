"""Server-enforced run lifecycle state machine and hard-pause gate guards."""

from __future__ import annotations

from enum import StrEnum

from app.db.models import RunRow
from app.db.repo import RunRepository


class RunState(StrEnum):
    """Lifecycle states for a RivalDiff competitor monitoring run."""

    CREATED = "CREATED"
    INGESTING = "INGESTING"
    FAILED = "FAILED"
    BASELINE_SAVED = "BASELINE_SAVED"
    DIFFING = "DIFFING"
    NO_MATERIAL_CHANGE = "NO_MATERIAL_CHANGE"
    CLASSIFYING = "CLASSIFYING"
    AWAITING_HUMAN_REVIEW = "AWAITING_HUMAN_REVIEW"
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    DECISIONS_SUBMITTED = "DECISIONS_SUBMITTED"
    COMPLETED_NO_ACTION = "COMPLETED_NO_ACTION"
    SYNTHESIZING = "SYNTHESIZING"
    AWAITING_DRAFT_REVIEW = "AWAITING_DRAFT_REVIEW"
    COMPLETED = "COMPLETED"


ALLOWED_TRANSITIONS: dict[RunState, dict[str, RunState]] = {
    RunState.CREATED: {
        "start_ingest": RunState.INGESTING,
        "fail": RunState.FAILED,
    },
    RunState.INGESTING: {
        "fail": RunState.FAILED,
        "baseline_saved": RunState.BASELINE_SAVED,
        "start_diff": RunState.DIFFING,
    },
    RunState.FAILED: {},
    RunState.BASELINE_SAVED: {},
    RunState.DIFFING: {
        "no_material_change": RunState.NO_MATERIAL_CHANGE,
        "material_chunks_found": RunState.CLASSIFYING,
        "fail": RunState.FAILED,
    },
    RunState.NO_MATERIAL_CHANGE: {},
    RunState.CLASSIFYING: {
        "signals_verified": RunState.AWAITING_HUMAN_REVIEW,
        "llm_unavailable": RunState.LLM_UNAVAILABLE,
        "fail": RunState.FAILED,
    },
    RunState.AWAITING_HUMAN_REVIEW: {
        "decision_saved": RunState.AWAITING_HUMAN_REVIEW,
        "submit_decisions": RunState.DECISIONS_SUBMITTED,
    },
    RunState.LLM_UNAVAILABLE: {
        "retry_classification": RunState.CLASSIFYING,
        "review_manually": RunState.AWAITING_HUMAN_REVIEW,
    },
    RunState.DECISIONS_SUBMITTED: {
        "no_material_threats": RunState.COMPLETED_NO_ACTION,
        "start_synthesis": RunState.SYNTHESIZING,
    },
    RunState.COMPLETED_NO_ACTION: {},
    RunState.SYNTHESIZING: {
        "synthesis_completed": RunState.AWAITING_DRAFT_REVIEW,
        "fail": RunState.FAILED,
    },
    RunState.AWAITING_DRAFT_REVIEW: {
        "all_drafts_reviewed": RunState.COMPLETED,
    },
    RunState.COMPLETED: {},
}


class IllegalTransition(Exception):
    """Raised when a run state transition or gated action is disallowed in the current state."""

    def __init__(
        self,
        current_state: RunState,
        event: str,
        allowed_events: list[str],
    ) -> None:
        self.current_state = current_state
        self.event = event
        self.allowed_events = allowed_events
        super().__init__(
            f"Illegal transition/action '{event}' from state '{current_state.value}'; "
            f"allowed events: {allowed_events}"
        )


def transition(
    repo: RunRepository,
    run_id: str,
    event: str,
    *,
    error_message: str | None = None,
) -> RunState:
    """Validate and apply a state transition for a run via the repository."""
    run = repo.get_run(run_id)
    if run is None:
        raise KeyError(f"Run not found: {run_id}")

    current_state = RunState(run.state)
    allowed_map = ALLOWED_TRANSITIONS.get(current_state, {})
    if event not in allowed_map:
        raise IllegalTransition(
            current_state=current_state,
            event=event,
            allowed_events=list(allowed_map.keys()),
        )

    next_state = allowed_map[event]
    repo.set_run_state(run_id, next_state.value, error_message=error_message)
    return next_state


def require_state(
    repo: RunRepository,
    run_id: str,
    allowed: set[RunState],
    action: str,
) -> RunRow:
    """Ensure a run exists and is currently in one of the allowed states for an action."""
    run = repo.get_run(run_id)
    if run is None:
        raise KeyError(f"Run not found: {run_id}")

    current_state = RunState(run.state)
    if current_state not in allowed:
        allowed_events = list(ALLOWED_TRANSITIONS.get(current_state, {}).keys())
        raise IllegalTransition(
            current_state=current_state,
            event=action,
            allowed_events=allowed_events,
        )

    return run
