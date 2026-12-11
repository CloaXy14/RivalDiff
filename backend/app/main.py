"""FastAPI application entrypoint, state initialization, and global middleware."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api import routes_demo, routes_gate, routes_health, routes_runs, routes_synthesis
from app.api.routes_runs import MAX_PASTED_BYTES
from app.core.body_limit import DEFAULT_MAX_BODY_BYTES, BodySizeLimitMiddleware
from app.core.ratelimit import create_limiter
from app.core.redaction import configure_logging
from app.core.state_machine import IllegalTransition
from app.db.repo import RunRepository, create_db_engine
from app.llm.registry import load_registry
from app.llm.router import LLMRouter
from app.settings import Settings
from app.settings import settings as default_settings

_BYOK_KEY_HEADER = b"x-rivaldiff-byok-key"
PURGE_INTERVAL_SECONDS = 3600
# POST /api/runs: 3 URLs x (T-1 + T0) pasted fields, x2 for JSON escaping, + base JSON.
RUNS_MAX_BODY_BYTES = 3 * 2 * MAX_PASTED_BYTES * 2 + DEFAULT_MAX_BODY_BYTES

logger = structlog.get_logger(__name__)


async def purge_expired_periodically(repo: RunRepository, interval_seconds: float) -> None:
    """Run the TTL purge every interval (blueprint §3.5: at startup and hourly)."""
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            purged = await asyncio.to_thread(repo.purge_expired)
            logger.info("ttl_purge", purged_runs=purged)
        except Exception:
            logger.exception("ttl_purge_failed")


def create_app(
    app_settings: Settings | None = None,
    *,
    database_url: str | None = None,
    llm_router: LLMRouter | None = None,
) -> FastAPI:
    """Create and configure the RivalDiff FastAPI application."""
    active_settings = app_settings or default_settings
    configure_logging()
    registry = load_registry(app_settings=active_settings)
    engine = create_db_engine(database_url or active_settings.database_url)
    repo = RunRepository(engine)
    repo.create_tables()
    repo.purge_expired()

    router_obj = llm_router or LLMRouter(registry, app_settings=active_settings)
    limiter = create_limiter()

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        task = asyncio.create_task(purge_expired_periodically(repo, PURGE_INTERVAL_SECONDS))
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="RivalDiff API", version="0.1.0", lifespan=lifespan)
    app.state.settings = active_settings
    app.state.registry = registry
    app.state.repo = repo
    app.state.llm_router = router_obj
    app.state.limiter = limiter

    # Added before CORS so CORS stays outermost and 413 responses still carry CORS headers.
    app.add_middleware(
        BodySizeLimitMiddleware,
        route_limits={("POST", "/api/runs"): RUNS_MAX_BODY_BYTES},
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins_list,
        allow_methods=["*"],
        allow_headers=["*", "X-RivalDiff-BYOK-Provider", "X-RivalDiff-BYOK-Key"],
    )

    @app.middleware("http")
    async def strip_byok_key_header(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Strip BYOK secret header from ASGI scope before downstream handling/logging."""
        byok_key: str | None = None
        kept_headers: list[tuple[bytes, bytes]] = []
        for name, value in request.scope.get("headers", []):
            if name.lower() == _BYOK_KEY_HEADER:
                decoded = value.decode("utf-8", errors="ignore").strip()
                if decoded:
                    byok_key = decoded
            else:
                kept_headers.append((name, value))
        request.scope["headers"] = kept_headers
        request.state.byok_key = byok_key
        return await call_next(request)

    @app.exception_handler(IllegalTransition)
    async def handle_illegal_transition(
        request: Request,
        exc: IllegalTransition,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "error": "illegal_transition",
                "state": exc.current_state.value,
                "allowed": exc.allowed_events,
            },
        )

    @app.exception_handler(KeyError)
    async def handle_not_found(request: Request, exc: KeyError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "error": "not_found",
                "detail": str(exc),
            },
        )

    @app.exception_handler(RateLimitExceeded)
    async def handle_rate_limit(request: Request, exc: RateLimitExceeded) -> Response:
        return _rate_limit_exceeded_handler(request, exc)

    app.include_router(routes_health.router)
    app.include_router(routes_demo.router)
    app.include_router(routes_runs.router)
    app.include_router(routes_gate.router)
    app.include_router(routes_synthesis.router)
    return app


app = create_app()
