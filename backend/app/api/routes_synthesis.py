"""Stance-conditioned synthesis and founder draft review endpoints."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, model_validator

from app.api.routes_runs import extract_byok
from app.core.audit import append_audit
from app.core.orchestrator import execute_synthesis
from app.core.state_machine import RunState, require_state, transition
from app.db.models import utcnow
from app.db.repo import RunRepository
from app.llm.router import LLMRouter
from app.settings import Settings
from app.settings import settings as default_settings

router = APIRouter(prefix="/api/runs", tags=["synthesis"])


class DraftReviewIn(BaseModel):
    """Founder review action for a single battlecard or copy draft."""

    model_config = ConfigDict(extra="forbid")

    review_status: Literal["accepted", "edited", "rejected"]
    edited_text: str | None = None

    @model_validator(mode="after")
    def _validate_edited_text(self) -> DraftReviewIn:
        if self.review_status == "edited" and (
            self.edited_text is None or not self.edited_text.strip()
        ):
            raise ValueError("edited_text is required and must be non-empty when editing a draft")
        return self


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


@router.post("/{run_id}/synthesize")
async def synthesize_run(run_id: str, request: Request) -> dict[str, Any]:
    """Run Stage 5 synthesis solely from server-persisted Material Threat decisions."""
    active_settings = _get_settings(request)
    repo = _get_repo(request)
    llm_router = _get_router(request)
    byok = extract_byok(request)

    final_state = await execute_synthesis(
        repo,
        llm_router,
        run_id,
        app_settings=active_settings,
        byok=byok,
    )
    return {
        "run_id": run_id,
        "state": final_state.value,
        "drafts_count": len(repo.list_drafts(run_id)),
    }


@router.put("/{run_id}/drafts/{draft_id}")
async def review_draft(
    run_id: str,
    draft_id: str,
    payload: DraftReviewIn,
    request: Request,
) -> dict[str, Any]:
    """Record founder acceptance, edit, or rejection for one generated draft."""
    repo = _get_repo(request)
    require_state(repo, run_id, {RunState.AWAITING_DRAFT_REVIEW}, "draft_reviewed")

    existing = repo.get_draft(run_id, draft_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Draft not found: {draft_id}",
        )

    edited_text = payload.edited_text.strip() if payload.edited_text is not None else None
    updated = repo.update_draft_review(
        run_id,
        draft_id,
        payload.review_status,
        edited_text,
        utcnow(),
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Draft not found: {draft_id}",
        )

    append_audit(
        repo,
        run_id,
        "draft_reviewed",
        "founder",
        {
            "draft_id": draft_id,
            "signal_id": updated.signal_id,
            "kind": updated.kind,
            "review_status": updated.review_status,
            "has_edited_text": bool(updated.edited_text),
        },
    )

    drafts = repo.list_drafts(run_id)
    pending_count = sum(1 for d in drafts if d.review_status == "pending")
    run_state = RunState.AWAITING_DRAFT_REVIEW
    if pending_count == 0:
        run_state = transition(repo, run_id, "all_drafts_reviewed")

    return {
        "draft": {
            "id": updated.id,
            "run_id": updated.run_id,
            "signal_id": updated.signal_id,
            "kind": updated.kind,
            "content": _safe_json_loads(updated.content_json, {}),
            "flags": _safe_json_loads(updated.flags_json, []),
            "review_status": updated.review_status,
            "edited_text": updated.edited_text,
            "reviewed_at": updated.reviewed_at.isoformat() if updated.reviewed_at else None,
            "generator": updated.generator,
        },
        "run_state": run_state.value,
        "pending_drafts": pending_count,
    }
