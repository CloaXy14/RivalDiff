"""End-to-end integration test for Scenario S3 zero-token deterministic short-circuit."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.core.audit import AuditLog, verify_audit_chain
from app.llm.registry import load_registry
from app.llm.router import LLMRouter
from app.main import create_app
from app.settings import Settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_FLASH_LITE_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"
)
GEMINI_FLASH_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
)


async def _noop_sleep(_seconds: float) -> None:
    return None


def _build_test_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    app_settings = Settings(
        _env_file=None,
        app_env="development",
        groq_api_key="gsk_" + "s3_test_key_001",
        gemini_api_key="AIza" + "SyS3TestKey002",
        openrouter_api_key="",
        ollama_base_url="",
        database_url=f"sqlite:///{tmp_path / 's3_short_circuit.db'}",
        enable_chaos=False,
    )
    registry = load_registry(app_settings=app_settings)
    router = LLMRouter(registry, app_settings=app_settings, sleep_fn=_noop_sleep)
    return create_app(
        app_settings=app_settings,
        database_url=app_settings.database_url,
        llm_router=router,
    )


@pytest.mark.asyncio
async def test_s3_short_circuit_e2e_spends_zero_tokens_and_blocks_synthesis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch)

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_URL).mock(return_value=httpx.Response(500))
        gem_lite_route = mock.post(GEMINI_FLASH_LITE_URL).mock(return_value=httpx.Response(500))
        gem_flash_route = mock.post(GEMINI_FLASH_URL).mock(return_value=httpx.Response(500))

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            created = await client.post(
                "/api/runs",
                json={"mode": "demo", "scenario_id": "s3_noise_only"},
            )
            assert created.status_code == 201
            run_id = created.json()["run_id"]

            run_resp = await client.get(f"/api/runs/{run_id}")
            assert run_resp.status_code == 200
            data = run_resp.json()

            assert data["state"] == "NO_MATERIAL_CHANGE"
            assert data["llm_calls"] == []
            assert data["signals"] == []
            assert data["diff"]["short_circuit"] is True
            assert data["diff"]["material_chunk_ids"] == []
            assert [chunk for chunk in data["diff"]["chunks"] if chunk["material"]] == []
            assert data["diff"]["noise_report"]["suppressed_count"] > 0

            assert data["frugality"]["diff_prompt_tokens_est"] == 0
            assert data["frugality"]["saved_pct_clean"] == 1.0
            assert data["frugality"]["saved_pct_raw"] == 1.0
            assert data["frugality"]["naive_tokens_clean"] > 0

            assert data["telemetry"]["successful_calls"] == 0
            assert data["telemetry"]["total_attempts"] == 0
            assert data["telemetry"]["cost_eur"] == 0.0

            assert not groq_route.called
            assert not gem_lite_route.called
            assert not gem_flash_route.called

            synth_resp = await client.post(f"/api/runs/{run_id}/synthesize")
            assert synth_resp.status_code == 409
            assert synth_resp.json()["error"] == "illegal_transition"
            assert synth_resp.json()["state"] == "NO_MATERIAL_CHANGE"

            audit_resp = await client.get(f"/api/runs/{run_id}/audit.json")
            assert audit_resp.status_code == 200
            audit_payload = audit_resp.json()
            assert audit_payload["diff"]["short_circuit"] is True
            assert audit_payload["diff"]["material_chunks"] == []
            assert audit_payload["outputs"] is None
            assert audit_payload["llm_usage"]["calls"] == []
            assert audit_payload["llm_usage"]["cost_eur"] == 0.0

            parsed_audit = AuditLog.model_validate(audit_payload)
            ok, head = verify_audit_chain(parsed_audit.events)
            assert ok is True
            assert head == parsed_audit.chain_head
