"""Adversarial regression tests added by Gate 2 Empirical Challenger for Phase 6."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from app.core.orchestrator import execute_ingest_diff_classify
from app.core.state_machine import RunState
from app.db.models import RunRow, utcnow
from app.db.repo import RunRepository, create_db_engine
from app.ingest.extractor import extract_blocks
from app.ingest.pii import scrub_extraction_result, scrub_text
from app.ingest.url_guard import UrlGuardError, validate_url_static
from app.llm.registry import load_registry
from app.llm.router import LLMRouter
from app.llm.schemas import FounderPositioning
from app.settings import Settings


@pytest.mark.parametrize(
    "bypass_url",
    [
        "https://example.com/./team",
        "https://example.com/pricing/../team",
        "https://example.com/pricing/../team/alice",
        "https://crunchbase.com/org/../person/alice",
        "https://github.com/features/../alice",
    ],
)
def test_denylist_rejects_dot_segment_path_traversal_bypass(bypass_url: str) -> None:
    """Dot-segments (`.` and `..`) must be normalized before denylist matching."""
    with pytest.raises(UrlGuardError) as exc_info:
        validate_url_static(bypass_url)
    assert exc_info.value.code == "DENYLIST_BLOCKED"


def test_pii_scrubs_percent_encoded_mailto_and_tel_cta_hrefs() -> None:
    """Percent-encoded mailto:/tel: hrefs must not leak PII into href_path or cta_raw_hrefs."""
    html = """
    <html lang="en"><body>
      <h1>Contact</h1>
      <a class="btn" href="mailto:ceo%40rival.io">Email CEO</a>
      <a class="btn" href="tel:%2B33612345678">Call Sales</a>
    </body></html>
    """
    ext = extract_blocks(html, "https://acme.example/pricing")
    scrubbed, counts = scrub_extraction_result(ext)
    serialized = json.dumps(scrubbed.model_dump(mode="json"))

    assert "ceo%40rival.io" not in serialized
    assert "ceo@rival.io" not in serialized
    assert "%2B33612345678" not in serialized
    assert "33612345678" not in serialized
    assert counts["emails"] >= 1
    assert counts["phones"] >= 1


def test_pii_preserves_standalone_asset_density_tokens() -> None:
    """Standalone retina density filenames (@2x.png) must not become [REDACTED_HANDLE]."""
    res = scrub_text("Use @2x.png and @3x.webp for retina displays.")
    assert "@2x.png" in res.text
    assert "@3x.webp" in res.text
    assert res.handles == 0


@pytest.mark.asyncio
async def test_live_failure_error_message_scrubs_raw_pii_from_exceptions_and_urls(
    tmp_path: Path,
) -> None:
    """FAILED error_message and ingest_errors must scrub raw PII alongside API keys."""
    db_url = f"sqlite:///{tmp_path / 'pii_err.db'}"
    settings = Settings(
        database_url=db_url,
        groq_api_key="",
        gemini_api_key="",
        openrouter_api_key="",
    )
    engine = create_db_engine(db_url)
    repo = RunRepository(engine)
    repo.create_tables()
    router = LLMRouter(load_registry(app_settings=settings), app_settings=settings)
    positioning = FounderPositioning(
        product_name="MyProd",
        positioning="Competitive intelligence for B2B SaaS teams",
        icp="B2B SaaS founders",
        key_differentiator="Deterministic diffs and human review gate",
    )

    # Case 1: unexpected exception containing both secret and raw email
    run1 = repo.create_run(
        RunRow(
            mode="live",
            state=RunState.CREATED.value,
            positioning_json=positioning.model_dump_json(),
            competitor_name="Acme",
            urls_json=json.dumps(["https://acme.example/pricing"]),
            baseline_source="stored",
            expires_at=utcnow(),
        )
    )

    def ok_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200,
            text="<html><body><p>Hello world pricing page</p></body></html>",
            headers={"content-type": "text/html"},
        )

    with patch(
        "app.core.orchestrator.extract_blocks",
        side_effect=RuntimeError("boom gsk_secret123 ceo@rival.io"),
    ):
        async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as hc1:
            state1 = await execute_ingest_diff_classify(
                repo,
                router,
                run1.id,
                app_settings=settings,
                ingest_http_client=hc1,
                dns_resolver=lambda h, p: ["93.184.216.34"],
            )

    persisted1 = repo.get_run(run1.id)
    assert persisted1 is not None
    assert state1 == RunState.FAILED
    assert persisted1.state == RunState.FAILED.value
    assert persisted1.error_message is not None
    assert "gsk_secret123" not in persisted1.error_message
    assert "ceo@rival.io" not in persisted1.error_message

    # Case 2: failed URL containing raw PII in query parameters
    run2 = repo.create_run(
        RunRow(
            mode="live",
            state=RunState.CREATED.value,
            positioning_json=positioning.model_dump_json(),
            competitor_name="Acme",
            urls_json=json.dumps(
                ["https://acme.example/pricing?email=ceo@rival.io&phone=+33612345678"]
            ),
            baseline_source="stored",
            expires_at=utcnow(),
        )
    )

    def bot_wall_handler(req: httpx.Request) -> httpx.Response:
        del req
        return httpx.Response(
            403,
            text="<html><body>cf-chl blocked</body></html>",
            headers={"content-type": "text/html"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(bot_wall_handler)) as hc2:
        state2 = await execute_ingest_diff_classify(
            repo,
            router,
            run2.id,
            app_settings=settings,
            ingest_http_client=hc2,
            dns_resolver=lambda h, p: ["93.184.216.34"],
        )

    persisted2 = repo.get_run(run2.id)
    assert persisted2 is not None
    assert state2 == RunState.FAILED
    assert persisted2.state == RunState.FAILED.value
    assert persisted2.error_message is not None
    assert "ceo@rival.io" not in persisted2.error_message
    assert "+33612345678" not in persisted2.error_message
