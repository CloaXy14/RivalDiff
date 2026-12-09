"""Unit tests for secret redaction, BYOK middleware stripping, healthz, and settings."""

import json
from typing import Any

import pytest
import structlog
from fastapi import Request
from fastapi.testclient import TestClient

from app.core.redaction import configure_logging, redact_str, redact_value
from app.main import create_app
from app.settings import Settings


def _synthetic_keys() -> dict[str, str]:
    """Construct synthetic secrets via concatenation to avoid static scanner false positives."""
    return {
        "groq": "gsk_" + "test123",
        "gemini": "AIza" + "SyTest123",
        "openrouter_v1": "sk-or-v1-" + "test123",
        "openrouter_legacy": "sk-or-" + "legacy123",
        "bearer_token": "jwt_" + "synthetic_token_456",
    }


def test_redact_str_masks_all_provider_keys_and_preserves_normal_text() -> None:
    keys = _synthetic_keys()
    raw = (
        f"groq={keys['groq']} gemini={keys['gemini']} "
        f"or1={keys['openrouter_v1']} or0={keys['openrouter_legacy']} "
        f"auth=Bearer {keys['bearer_token']} price=€2,000 per year"
    )
    redacted = redact_str(raw)

    for secret in keys.values():
        assert secret not in redacted
    assert "[REDACTED_GROQ_KEY]" in redacted
    assert "[REDACTED_GEMINI_KEY]" in redacted
    assert "[REDACTED_OPENROUTER_KEY]" in redacted
    assert "Bearer [REDACTED]" in redacted
    assert "€2,000 per year" in redacted


def test_redact_value_recursively_masks_sensitive_keys_and_values() -> None:
    keys = _synthetic_keys()
    payload: dict[str, Any] = {
        "headers": {
            "X-RivalDiff-BYOK-Key": keys["groq"],
            "Authorization": f"Bearer {keys['bearer_token']}",
            "Content-Type": "application/json",
        },
        "nested": [
            {"api_key": "plain-" + "secret-val", "apikey": "another-" + "val"},
            (
                {"groq_api_key": keys["groq"], "gemini_api_key": keys["gemini"]},
                {"openrouter_api_key": keys["openrouter_v1"]},
                {"token": "tok-" + "abc", "secret": "sec-" + "xyz"},
            ),
            f"inline leak {keys['gemini']}",
        ],
    }

    redacted = redact_value(payload)
    serialized = json.dumps(redacted)

    for secret in keys.values():
        assert secret not in serialized
    assert "plain-" + "secret-val" not in serialized
    assert "another-" + "val" not in serialized
    assert "tok-" + "abc" not in serialized
    assert "sec-" + "xyz" not in serialized
    assert redacted["headers"]["X-RivalDiff-BYOK-Key"] == "[REDACTED]"
    assert redacted["headers"]["Authorization"] == "[REDACTED]"
    assert redacted["headers"]["Content-Type"] == "application/json"


def test_structlog_json_output_redacts_keys_and_byok_headers(
    capsys: pytest.CaptureFixture[str],
) -> None:
    keys = _synthetic_keys()
    configure_logging()
    logger = structlog.get_logger("test_redaction")

    logger.info(
        "upstream_call_failed",
        headers={"X-RivalDiff-BYOK-Key": keys["groq"], "X-Other": "ok"},
        error=f"Invalid key {keys['gemini']} and {keys['openrouter_v1']}",
        authorization=f"Bearer {keys['bearer_token']}",
    )

    captured = capsys.readouterr()
    output = captured.out + captured.err
    for secret in keys.values():
        assert secret not in output

    parsed = json.loads(captured.out.strip())
    assert parsed["event"] == "upstream_call_failed"
    assert parsed["headers"]["X-RivalDiff-BYOK-Key"] == "[REDACTED]"
    assert parsed["headers"]["X-Other"] == "ok"
    assert parsed["authorization"] == "[REDACTED]"


def test_byok_middleware_strips_header_from_scope_and_keeps_request_state(
    capsys: pytest.CaptureFixture[str],
) -> None:
    keys = _synthetic_keys()
    test_app = create_app()
    observed: dict[str, Any] = {}

    @test_app.get("/_test/inspect-byok")
    async def inspect_byok(request: Request) -> dict[str, Any]:
        header_names = [name.lower() for name, _ in request.scope["headers"]]
        observed["header_names"] = header_names
        observed["raw_header_present"] = "x-rivaldiff-byok-key" in request.headers
        observed["state_byok_key"] = request.state.byok_key
        structlog.get_logger("middleware_test").info(
            "handled_request",
            scope_headers=dict(request.headers),
            byok_key=request.state.byok_key,
        )
        return {"ok": True}

    client = TestClient(test_app)
    resp = client.get(
        "/_test/inspect-byok",
        headers={
            "X-RivalDiff-BYOK-Key": keys["groq"],
            "X-RivalDiff-BYOK-Provider": "groq",
        },
    )
    assert resp.status_code == 200
    assert b"x-rivaldiff-byok-key" not in observed["header_names"]
    assert observed["raw_header_present"] is False
    assert observed["state_byok_key"] == keys["groq"]

    captured = capsys.readouterr()
    assert keys["groq"] not in (captured.out + captured.err)


def test_healthz_returns_200_with_expected_payload() -> None:
    client = TestClient(create_app())
    resp = client.get("/healthz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "app_env" in body
    assert "git_sha" in body


def test_settings_handles_empty_env_strings(monkeypatch: pytest.MonkeyPatch) -> None:
    env_vars = [
        "GROQ_API_KEY",
        "GEMINI_API_KEY",
        "OPENROUTER_API_KEY",
        "OLLAMA_BASE_URL",
        "APP_ENV",
        "CORS_ALLOWED_ORIGINS",
        "DATABASE_URL",
        "RUN_TTL_DAYS",
        "LIVE_RUNS_PER_IP_PER_HOUR",
        "SHARED_QUOTA_SAFETY_RATIO",
        "ENABLE_CHAOS",
        "GIT_SHA",
    ]
    for var in env_vars:
        monkeypatch.setenv(var, "")

    loaded = Settings(_env_file=None)
    assert loaded.app_env == "development"
    assert loaded.cors_allowed_origins == "http://localhost:5173"
    assert loaded.cors_origins_list == ["http://localhost:5173"]
    assert loaded.database_url == "sqlite:///./rivaldiff.db"
    assert loaded.run_ttl_days == 7
    assert loaded.live_runs_per_ip_per_hour == 6
    assert loaded.shared_quota_safety_ratio == 0.8
    assert loaded.enable_chaos is False
    assert loaded.git_sha == ""
