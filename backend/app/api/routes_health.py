"""Liveness and readiness endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from app.llm.registry import ProviderRegistry, load_registry, resolve_chain
from app.llm.router import LLMRouter
from app.settings import Settings
from app.settings import settings as default_settings

router = APIRouter()


@router.get("/healthz")
async def healthz(request: Request) -> dict[str, str]:
    """Return process liveness status without making external or DB calls."""
    active_settings: Settings = getattr(request.app.state, "settings", None) or default_settings
    return {
        "status": "ok",
        "app_env": active_settings.app_env,
        "git_sha": active_settings.git_sha,
    }


@router.get("/readyz")
async def readyz(request: Request) -> dict[str, Any]:
    """Return provider configuration, circuit breaker state, and quota estimates."""
    active_settings: Settings = getattr(request.app.state, "settings", None) or default_settings
    registry: ProviderRegistry = getattr(request.app.state, "registry", None) or load_registry(
        app_settings=active_settings
    )
    router_obj: LLMRouter = getattr(request.app.state, "llm_router", None) or LLMRouter(
        registry=registry, app_settings=active_settings
    )

    providers = resolve_chain(registry, "classify", app_settings=active_settings)
    return {
        "status": "ready",
        "providers": [
            {
                "id": p.id,
                "family": p.family,
                "model": p.model,
                "tier": p.tier,
                "available": p.available(),
            }
            for p in providers
        ],
        "open_circuits": router_obj.breaker.status_snapshot(),
        "shared_quota_remaining": {
            p.id: router_obj.quota.remaining_rpd_estimate(
                p, active_settings.shared_quota_safety_ratio
            )
            for p in providers
            if p.available()
        },
    }
