"""Demo scenario listing endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.ingest.demo_loader import list_scenarios

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.get("/scenarios")
async def get_demo_scenarios() -> dict[str, list[dict[str, Any]]]:
    """Return available deterministic demo scenarios sorted by ID."""
    scenarios = list_scenarios()
    return {"scenarios": [s.model_dump() for s in scenarios]}
