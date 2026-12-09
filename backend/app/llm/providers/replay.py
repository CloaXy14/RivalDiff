"""Cached demo replay fixture loader (always re-validated through Pydantic + verifier)."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.llm.providers.base import ProviderResponse, ReplayUnavailableError, TokenUsage


class ReplayUsage(BaseModel):
    """Recorded provider token counts from a live replay capture."""

    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0


class ReplayArtifact(BaseModel):
    """Schema for demo/scenarios/<id>/replay_call1.json."""

    model_config = ConfigDict(extra="forbid")

    recorded_at: str
    provider: str
    model: str
    prompt_version: str
    prompt_sha256: str
    usage: ReplayUsage
    raw_response_text: str


class ReplayProvider:
    """Loads recorded Call 1 JSON output when live free-tier endpoints are exhausted."""

    @staticmethod
    def load(path: Path) -> tuple[ReplayArtifact, ProviderResponse]:
        if not path.is_file():
            raise ReplayUnavailableError(f"Replay fixture not found: {path}")
        try:
            artifact = ReplayArtifact.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ReplayUnavailableError(f"Invalid replay fixture {path}: {exc}") from exc

        response = ProviderResponse(
            text=artifact.raw_response_text,
            usage=TokenUsage(
                prompt_tokens=artifact.usage.prompt_tokens,
                completion_tokens=artifact.usage.completion_tokens,
                reasoning_tokens=artifact.usage.reasoning_tokens,
                tokens_source="recorded",
            ),
            http_status=200,
            latency_ms=0,
        )
        return artifact, response
