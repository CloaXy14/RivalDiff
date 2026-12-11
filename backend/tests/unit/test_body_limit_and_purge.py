"""Request body cap (blueprint §10.7) and hourly TTL purge loop (§3.5)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.body_limit import DEFAULT_MAX_BODY_BYTES
from app.main import RUNS_MAX_BODY_BYTES, create_app, purge_expired_periodically
from app.settings import Settings


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    app_settings = Settings(
        _env_file=None,
        groq_api_key="",
        gemini_api_key="",
        openrouter_api_key="",
        ollama_base_url="",
        database_url=f"sqlite:///{tmp_path / 'limit.db'}",
    )
    app = create_app(app_settings=app_settings, database_url=app_settings.database_url)
    with TestClient(app) as test_client:
        yield test_client


def test_oversized_body_rejected_with_413(client: TestClient) -> None:
    res = client.put(
        "/api/runs/r1/signals/s1/gut",
        content=b"x" * (DEFAULT_MAX_BODY_BYTES + 1),
        headers={"content-type": "application/json"},
    )
    assert res.status_code == 413
    assert res.json() == {"error": "payload_too_large", "max_bytes": DEFAULT_MAX_BODY_BYTES}


def test_chunked_body_without_content_length_is_capped(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(DEFAULT_MAX_BODY_BYTES // 1024 + 2):
            yield b"x" * 1024

    res = client.put(
        "/api/runs/r1/signals/s1/gut",
        content=chunks(),
        headers={"content-type": "application/json"},
    )
    assert res.status_code == 413


def test_small_body_passes_through(client: TestClient) -> None:
    res = client.put("/api/runs/r1/signals/s1/gut", json={"gut_verdict": "threat"})
    assert res.status_code != 413


def test_create_run_allows_pasted_payload_above_default_cap(client: TestClient) -> None:
    body = b'{"pad": "' + b"x" * (DEFAULT_MAX_BODY_BYTES * 3) + b'"}'
    assert len(body) < RUNS_MAX_BODY_BYTES
    res = client.post("/api/runs", content=body, headers={"content-type": "application/json"})
    assert res.status_code != 413


def test_create_run_rejects_body_above_runs_cap(client: TestClient) -> None:
    res = client.post(
        "/api/runs",
        content=b"x" * (RUNS_MAX_BODY_BYTES + 1),
        headers={"content-type": "application/json"},
    )
    assert res.status_code == 413


class _FlakyRepo:
    def __init__(self) -> None:
        self.calls = 0

    def purge_expired(self) -> int:
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("db locked")
        return 0


@pytest.mark.asyncio
async def test_purge_loop_repeats_and_survives_errors() -> None:
    repo = _FlakyRepo()
    task = asyncio.create_task(purge_expired_periodically(repo, 0.01))  # type: ignore[arg-type]
    await asyncio.sleep(0.2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert repo.calls >= 3
