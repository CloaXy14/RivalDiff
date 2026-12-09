"""OpenAI-compatible raw REST adapter (Groq, OpenRouter :free, Ollama)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.core.telemetry import estimate_messages_tokens, estimate_tokens
from app.llm.providers.base import (
    AuthError,
    ProviderError,
    ProviderResponse,
    RateLimitedError,
    TimeoutOrServerError,
    TokenUsage,
)
from app.llm.registry import ResolvedProvider
from app.llm.schemas import ChatMessage


def _parse_retry_after(headers: httpx.Headers) -> float | None:
    raw = headers.get("retry-after")
    if not raw:
        return None
    try:
        return max(0.0, float(raw.strip()))
    except ValueError:
        return None


def _parse_remaining_tokens(headers: httpx.Headers) -> int | None:
    raw = headers.get("x-ratelimit-remaining-tokens")
    if not raw:
        return None
    try:
        return int(raw.strip())
    except ValueError:
        return None


class OpenAICompatAdapter:
    """Calls /chat/completions endpoints using raw httpx."""

    def __init__(
        self,
        provider: ResolvedProvider,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.provider = provider
        self._client = client

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        max_tokens: int,
    ) -> ProviderResponse:
        url = f"{self.provider.base_url}/chat/completions"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.provider.api_key:
            headers["Authorization"] = f"Bearer {self.provider.api_key}"

        payload: dict[str, Any] = {
            "model": self.provider.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": max_tokens,
        }
        for key in ("temperature", "seed", "reasoning_effort"):
            if key in self.provider.params:
                payload[key] = self.provider.params[key]
        if self.provider.json_mode == "response_format_json_object":
            payload["response_format"] = {"type": "json_object"}

        timeout = httpx.Timeout(connect=5.0, read=25.0, write=5.0, pool=5.0)
        start = time.monotonic()

        try:
            if self._client is not None:
                resp = await self._client.post(url, headers=headers, json=payload, timeout=timeout)
            else:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(url, headers=headers, json=payload)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TimeoutOrServerError(f"{self.provider.id}: transport error: {exc}") from exc

        latency_ms = max(0, int((time.monotonic() - start) * 1000))

        if resp.status_code in (401, 403):
            raise AuthError(
                f"{self.provider.id}: authentication rejected ({resp.status_code})",
                http_status=resp.status_code,
            )
        if resp.status_code == 429:
            raise RateLimitedError(
                f"{self.provider.id}: HTTP 429 rate limited",
                retry_after=_parse_retry_after(resp.headers),
                http_status=429,
            )
        if resp.status_code >= 500:
            raise TimeoutOrServerError(
                f"{self.provider.id}: HTTP {resp.status_code} server error",
                http_status=resp.status_code,
            )
        if resp.status_code >= 400:
            raise ProviderError(
                f"{self.provider.id}: HTTP {resp.status_code} client error",
                http_status=resp.status_code,
            )

        data = resp.json()
        choices = data.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise ProviderError(f"{self.provider.id}: missing choices in response")
        message_obj = choices[0].get("message") or {}
        text = str(message_obj.get("content") or "")

        usage_obj = data.get("usage")
        if (
            isinstance(usage_obj, dict)
            and isinstance(usage_obj.get("prompt_tokens"), int)
            and isinstance(usage_obj.get("completion_tokens"), int)
        ):
            details = usage_obj.get("completion_tokens_details") or {}
            reasoning_tokens = (
                int(details.get("reasoning_tokens", 0)) if isinstance(details, dict) else 0
            )
            usage = TokenUsage(
                prompt_tokens=int(usage_obj["prompt_tokens"]),
                completion_tokens=int(usage_obj["completion_tokens"]),
                reasoning_tokens=reasoning_tokens,
                tokens_source="provider",
            )
        else:
            usage = TokenUsage(
                prompt_tokens=estimate_messages_tokens(messages),
                completion_tokens=estimate_tokens(text),
                reasoning_tokens=0,
                tokens_source="estimated",
            )

        return ProviderResponse(
            text=text,
            usage=usage,
            http_status=resp.status_code,
            latency_ms=latency_ms,
            remaining_tokens=_parse_remaining_tokens(resp.headers),
        )
