"""Google AI Studio Gemini REST API adapter (free tier)."""

from __future__ import annotations

import re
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

_RETRY_DELAY_RE = re.compile(r"^(\d+(?:\.\d+)?)s$")


def _extract_gemini_retry_delay(resp: httpx.Response) -> float | None:
    raw_header = resp.headers.get("retry-after")
    if raw_header:
        try:
            return max(0.0, float(raw_header.strip()))
        except ValueError:
            pass
    try:
        body = resp.json()
    except Exception:
        return None
    details = body.get("error", {}).get("details", [])
    if isinstance(details, list):
        for detail in details:
            if not isinstance(detail, dict):
                continue
            if "RetryInfo" in str(detail.get("@type", "")):
                delay = str(detail.get("retryDelay", "")).strip()
                match = _RETRY_DELAY_RE.match(delay)
                if match:
                    return float(match.group(1))
    return None


class GeminiAdapter:
    """Calls Gemini generateContent REST endpoints using x-goog-api-key header."""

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
        url = f"{self.provider.base_url}/models/{self.provider.model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.provider.api_key,
        }

        system_parts = [m.content for m in messages if m.role == "system"]
        contents = [
            {
                "role": "user" if m.role == "user" else "model",
                "parts": [{"text": m.content}],
            }
            for m in messages
            if m.role != "system"
        ]

        generation_config: dict[str, Any] = {
            "temperature": self.provider.params.get("temperature", 0.2),
            "maxOutputTokens": max_tokens,
        }
        if self.provider.json_mode == "response_mime_type_json":
            generation_config["responseMimeType"] = "application/json"
        if "thinking_budget" in self.provider.params:
            generation_config["thinkingConfig"] = {
                "thinkingBudget": int(self.provider.params["thinking_budget"])
            }

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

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
                f"{self.provider.id}: Gemini HTTP 429 / RESOURCE_EXHAUSTED",
                retry_after=_extract_gemini_retry_delay(resp),
                http_status=429,
            )
        if resp.status_code >= 500:
            raise TimeoutOrServerError(
                f"{self.provider.id}: HTTP {resp.status_code} server error",
                http_status=resp.status_code,
            )
        if resp.status_code >= 400:
            try:
                status_str = resp.json().get("error", {}).get("status", "")
            except Exception:
                status_str = ""
            if status_str == "RESOURCE_EXHAUSTED":
                raise RateLimitedError(
                    f"{self.provider.id}: Gemini RESOURCE_EXHAUSTED",
                    retry_after=_extract_gemini_retry_delay(resp),
                    http_status=resp.status_code,
                )
            raise ProviderError(
                f"{self.provider.id}: HTTP {resp.status_code} client error",
                http_status=resp.status_code,
            )

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates or not isinstance(candidates[0], dict):
            raise ProviderError(f"{self.provider.id}: missing candidates in response")
        parts = candidates[0].get("content", {}).get("parts", [])
        text_chunks = [
            str(part["text"])
            for part in parts
            if isinstance(part, dict) and "text" in part and not part.get("thought")
        ]
        text = "".join(text_chunks)

        meta = data.get("usageMetadata")
        if (
            isinstance(meta, dict)
            and isinstance(meta.get("promptTokenCount"), int)
            and isinstance(meta.get("candidatesTokenCount"), int)
        ):
            usage = TokenUsage(
                prompt_tokens=int(meta["promptTokenCount"]),
                completion_tokens=int(meta["candidatesTokenCount"]),
                reasoning_tokens=int(meta.get("thoughtsTokenCount", 0) or 0),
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
        )
