"""Resilient free-tier LLM router with retries, circuit breaker, repair, and fallbacks."""

from __future__ import annotations

import asyncio
import json
import random
import re
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.telemetry import estimate_messages_tokens
from app.llm.breaker import CircuitBreaker
from app.llm.chaos import maybe_inject_chaos
from app.llm.providers.base import (
    AuthError,
    LLMProviderAdapter,
    ProviderError,
    RateLimitedError,
    TimeoutOrServerError,
    TokenUsage,
)
from app.llm.providers.gemini import GeminiAdapter
from app.llm.providers.openai_compat import OpenAICompatAdapter
from app.llm.providers.replay import ReplayProvider
from app.llm.registry import (
    ByokConfig,
    ProviderRegistry,
    ResolvedProvider,
    load_registry,
    resolve_chain,
)
from app.llm.schemas import (
    ApprovedSignalInput,
    ChatMessage,
    FounderPositioning,
    SynthesisOutput,
)
from app.llm.template_synth import synthesize_from_templates
from app.settings import Settings
from app.settings import settings as default_settings

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
_FENCE_START_RE = re.compile(r"^\s*```(?:json)?\s*", re.IGNORECASE)
_FENCE_END_RE = re.compile(r"\s*```\s*$")


def extract_json_object(text: str) -> str:
    """Strip reasoning blocks and markdown fences, then extract the first balanced JSON object."""
    cleaned = _THINK_BLOCK_RE.sub("", text).strip()
    if cleaned.startswith("```"):
        cleaned = _FENCE_START_RE.sub("", cleaned, count=1)
        cleaned = _FENCE_END_RE.sub("", cleaned, count=1).strip()

    start_idx = cleaned.find("{")
    if start_idx == -1:
        raise ValueError("No JSON object found in model response")

    depth = 0
    in_string = False
    escaped = False
    for idx in range(start_idx, len(cleaned)):
        ch = cleaned[idx]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return cleaned[start_idx : idx + 1]

    raise ValueError("Unterminated JSON object in model response")


def repair_prompt(err: Exception) -> str:
    """Build a focused schema/JSON repair instruction for a single retry on the same provider."""
    if isinstance(err, ValidationError):
        items = [
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}" for e in err.errors()[:8]
        ]
        summary = "; ".join(items)
    else:
        summary = str(err)
    return (
        f"Your previous output failed validation with these errors: {summary}. "
        "Return ONLY the corrected JSON object. Do not add commentary."
    )


AttemptStatus = Literal[
    "ok",
    "rate_limited",
    "timeout_or_5xx",
    "auth_error",
    "schema_invalid",
    "provider_error",
    "skipped",
]


class AttemptRecord(BaseModel):
    """Telemetry record for a single provider routing step."""

    model_config = ConfigDict(extra="forbid")

    attempt: int
    provider_id: str
    model: str
    tier: str
    status: AttemptStatus
    http_status: int | None = None
    latency_ms: int = 0
    usage: TokenUsage = Field(default_factory=TokenUsage)
    fallback_reason: str | None = None
    prompt_version: str = ""
    prompt_sha256: str = ""
    byok: bool = False
    chaos_injected: bool = False
    replayed: bool = False


class RunContext(BaseModel):
    """Per-run execution metadata passed to LLMRouter."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["demo", "live", "replay"] = "demo"
    byok: ByokConfig | None = None
    chaos_enabled: bool = False
    replay_path: Path | None = None
    scenario_id: str | None = None


class RouterResult[T: BaseModel](BaseModel):
    """Validated structured response and attempt telemetry from LLMRouter."""

    model_config = ConfigDict(extra="forbid")

    parsed: T
    provider_id: str
    model: str
    tier: str
    is_byok: bool = False
    replayed: bool = False
    replay_recorded_at: str | None = None
    attempts: list[AttemptRecord]


class LLMUnavailableError(RuntimeError):
    """Raised in live Call 1 mode when all configured free-tier providers fail or exhaust quota."""

    def __init__(self, attempts: list[AttemptRecord], retry_after_s: int | None = None) -> None:
        self.attempts = attempts
        self.retry_after_s = retry_after_s
        super().__init__("All free-tier LLM providers are currently unavailable")


class SynthesisFallbackRequired(RuntimeError):
    """Raised when Call 2 exhausts all free-tier providers and should drop to template_synth."""

    def __init__(self, attempts: list[AttemptRecord]) -> None:
        self.attempts = attempts
        super().__init__("Call 2 exhausted free-tier providers; falling back to template synthesis")


class QuotaTracker:
    """In-memory per-provider shared-quota guard (BYOK requests bypass)."""

    def __init__(self) -> None:
        self._daily_requests: dict[str, int] = defaultdict(int)
        self._remaining_tokens: dict[str, int] = {}

    def would_exceed(
        self,
        provider: ResolvedProvider,
        estimated_tokens: int,
        safety_ratio: float = 0.8,
    ) -> bool:
        if provider.is_byok:
            return False
        remaining = self._remaining_tokens.get(provider.id)
        if remaining is not None and remaining < estimated_tokens:
            return True
        if estimated_tokens > provider.limits.tpm:
            return True
        max_rpd = max(1, int(provider.limits.rpd * safety_ratio))
        if self._daily_requests[provider.id] >= max_rpd:
            return True
        return False

    def record_response(self, provider: ResolvedProvider, remaining_tokens: int | None) -> None:
        if provider.is_byok:
            return
        self._daily_requests[provider.id] += 1
        if remaining_tokens is not None:
            self._remaining_tokens[provider.id] = remaining_tokens

    def remaining_rpd_estimate(
        self,
        provider: ResolvedProvider,
        safety_ratio: float = 0.8,
    ) -> int:
        max_rpd = max(1, int(provider.limits.rpd * safety_ratio))
        return max(0, max_rpd - self._daily_requests[provider.id])

    def reset(self) -> None:
        self._daily_requests.clear()
        self._remaining_tokens.clear()


class LLMRouter:
    """Executes structured free-tier LLM calls with retries, circuit breaker, and fallback."""

    def __init__(
        self,
        registry: ProviderRegistry | None = None,
        *,
        app_settings: Settings | None = None,
        breaker: CircuitBreaker | None = None,
        quota: QuotaTracker | None = None,
        http_client: httpx.AsyncClient | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.settings = app_settings or default_settings
        self.registry = registry or load_registry(app_settings=self.settings)
        self.clock = clock or time.monotonic
        self.breaker = breaker or CircuitBreaker(clock=self.clock)
        self.quota = quota or QuotaTracker()
        self.http_client = http_client
        self.sleep_fn = sleep_fn or asyncio.sleep

    def _adapter_for(self, provider: ResolvedProvider) -> LLMProviderAdapter:
        if provider.kind == "gemini":
            return GeminiAdapter(provider, client=self.http_client)
        return OpenAICompatAdapter(provider, client=self.http_client)

    async def call_structured[T: BaseModel](
        self,
        task_name: Literal["classify", "synthesize"],
        messages: list[ChatMessage],
        schema: type[T],
        ctx: RunContext,
        *,
        max_output_tokens: int,
        prompt_version: str = "",
        prompt_sha256: str = "",
    ) -> RouterResult[T]:
        """Run structured call across the fallback chain until validated output or fallback."""
        deadline = self.clock() + self.registry.policy.router_deadline_seconds
        max_attempts = self.registry.policy.max_attempts_per_call
        attempts: list[AttemptRecord] = []
        executed_attempts = 0
        est_input_tokens = estimate_messages_tokens(messages)

        chain = resolve_chain(self.registry, task_name, app_settings=self.settings, byok=ctx.byok)

        for prov in chain:
            if not prov.available():
                continue
            if self.breaker.is_open(prov.id):
                attempts.append(
                    AttemptRecord(
                        attempt=len(attempts) + 1,
                        provider_id=prov.id,
                        model=prov.model,
                        tier=prov.tier,
                        status="skipped",
                        fallback_reason="circuit_open",
                        prompt_version=prompt_version,
                        prompt_sha256=prompt_sha256,
                        byok=prov.is_byok,
                    )
                )
                continue
            if not prov.is_byok and self.quota.would_exceed(
                prov, est_input_tokens, self.settings.shared_quota_safety_ratio
            ):
                attempts.append(
                    AttemptRecord(
                        attempt=len(attempts) + 1,
                        provider_id=prov.id,
                        model=prov.model,
                        tier=prov.tier,
                        status="skipped",
                        fallback_reason="shared_quota_guard",
                        prompt_version=prompt_version,
                        prompt_sha256=prompt_sha256,
                        byok=prov.is_byok,
                    )
                )
                continue

            adapter = self._adapter_for(prov)
            current_messages = list(messages)

            for attempt_on_provider in (1, 2):
                if self.clock() > deadline or executed_attempts >= max_attempts:
                    return self._terminal_fallback(
                        task_name, schema, ctx, attempts, prompt_version, prompt_sha256
                    )

                executed_attempts += 1
                try:
                    maybe_inject_chaos(
                        prov.id,
                        chaos_enabled=ctx.chaos_enabled,
                        mode=ctx.mode,
                        attempt_on_provider=attempt_on_provider,
                    )
                    resp = await adapter.complete(
                        current_messages,
                        max_tokens=max_output_tokens,
                    )
                except RateLimitedError as exc:
                    self.breaker.open(prov.id, seconds=exc.retry_after or 60.0)
                    attempts.append(
                        AttemptRecord(
                            attempt=len(attempts) + 1,
                            provider_id=prov.id,
                            model=prov.model,
                            tier=prov.tier,
                            status="rate_limited",
                            http_status=exc.http_status,
                            fallback_reason=(
                                "chaos_rate_limited" if exc.chaos_injected else "rate_limited"
                            ),
                            prompt_version=prompt_version,
                            prompt_sha256=prompt_sha256,
                            byok=prov.is_byok,
                            chaos_injected=exc.chaos_injected,
                        )
                    )
                    if (
                        attempt_on_provider == 1
                        and exc.retry_after is not None
                        and exc.retry_after <= 2.0
                    ):
                        await self.sleep_fn(exc.retry_after)
                        continue
                    break
                except TimeoutOrServerError as exc:
                    attempts.append(
                        AttemptRecord(
                            attempt=len(attempts) + 1,
                            provider_id=prov.id,
                            model=prov.model,
                            tier=prov.tier,
                            status="timeout_or_5xx",
                            http_status=exc.http_status,
                            fallback_reason="timeout_or_5xx",
                            prompt_version=prompt_version,
                            prompt_sha256=prompt_sha256,
                            byok=prov.is_byok,
                        )
                    )
                    if attempt_on_provider == 1:
                        backoff = 0.5 * (2**attempt_on_provider) + random.uniform(0.0, 0.25)
                        await self.sleep_fn(backoff)
                        continue
                    self.breaker.open(prov.id, seconds=30.0)
                    break
                except AuthError as exc:
                    attempts.append(
                        AttemptRecord(
                            attempt=len(attempts) + 1,
                            provider_id=prov.id,
                            model=prov.model,
                            tier=prov.tier,
                            status="auth_error",
                            http_status=exc.http_status,
                            fallback_reason="auth_error",
                            prompt_version=prompt_version,
                            prompt_sha256=prompt_sha256,
                            byok=prov.is_byok,
                        )
                    )
                    break
                except ProviderError as exc:
                    attempts.append(
                        AttemptRecord(
                            attempt=len(attempts) + 1,
                            provider_id=prov.id,
                            model=prov.model,
                            tier=prov.tier,
                            status="provider_error",
                            http_status=exc.http_status,
                            fallback_reason=str(exc)[:120],
                            prompt_version=prompt_version,
                            prompt_sha256=prompt_sha256,
                            byok=prov.is_byok,
                        )
                    )
                    break

                self.quota.record_response(prov, resp.remaining_tokens)

                try:
                    raw_obj = extract_json_object(resp.text)
                    parsed = schema.model_validate_json(raw_obj)
                    attempts.append(
                        AttemptRecord(
                            attempt=len(attempts) + 1,
                            provider_id=prov.id,
                            model=prov.model,
                            tier=prov.tier,
                            status="ok",
                            http_status=resp.http_status,
                            latency_ms=resp.latency_ms,
                            usage=resp.usage,
                            prompt_version=prompt_version,
                            prompt_sha256=prompt_sha256,
                            byok=prov.is_byok,
                        )
                    )
                    return RouterResult(
                        parsed=parsed,
                        provider_id=prov.id,
                        model=prov.model,
                        tier=prov.tier,
                        is_byok=prov.is_byok,
                        replayed=False,
                        attempts=attempts,
                    )
                except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                    attempts.append(
                        AttemptRecord(
                            attempt=len(attempts) + 1,
                            provider_id=prov.id,
                            model=prov.model,
                            tier=prov.tier,
                            status="schema_invalid",
                            http_status=resp.http_status,
                            latency_ms=resp.latency_ms,
                            usage=resp.usage,
                            fallback_reason="schema_invalid",
                            prompt_version=prompt_version,
                            prompt_sha256=prompt_sha256,
                            byok=prov.is_byok,
                        )
                    )
                    if attempt_on_provider == 1:
                        current_messages = list(messages) + [
                            ChatMessage(role="assistant", content=resp.text[:4000]),
                            ChatMessage(role="user", content=repair_prompt(exc)),
                        ]
                        continue
                    break

        return self._terminal_fallback(
            task_name, schema, ctx, attempts, prompt_version, prompt_sha256
        )

    def _terminal_fallback[T: BaseModel](
        self,
        task_name: Literal["classify", "synthesize"],
        schema: type[T],
        ctx: RunContext,
        attempts: list[AttemptRecord],
        prompt_version: str,
        prompt_sha256: str,
    ) -> RouterResult[T]:
        if task_name == "classify" and ctx.mode == "demo" and ctx.replay_path is not None:
            artifact, replay_resp = ReplayProvider.load(ctx.replay_path)
            parsed = schema.model_validate_json(extract_json_object(replay_resp.text))
            attempts.append(
                AttemptRecord(
                    attempt=len(attempts) + 1,
                    provider_id=artifact.provider,
                    model=artifact.model,
                    tier="free",
                    status="ok",
                    http_status=200,
                    latency_ms=0,
                    usage=replay_resp.usage,
                    fallback_reason="demo_replay",
                    prompt_version=prompt_version or artifact.prompt_version,
                    prompt_sha256=prompt_sha256 or artifact.prompt_sha256,
                    replayed=True,
                )
            )
            return RouterResult(
                parsed=parsed,
                provider_id=artifact.provider,
                model=artifact.model,
                tier="free",
                replayed=True,
                replay_recorded_at=artifact.recorded_at,
                attempts=attempts,
            )

        if task_name == "classify":
            raise LLMUnavailableError(
                attempts=attempts,
                retry_after_s=self.breaker.shortest_open_seconds(),
            )
        raise SynthesisFallbackRequired(attempts=attempts)

    async def call_synthesize_with_fallback(
        self,
        messages: list[ChatMessage],
        ctx: RunContext,
        approved: list[ApprovedSignalInput],
        positioning: FounderPositioning,
        competitor_name: str,
        *,
        max_output_tokens: int,
        prompt_version: str = "",
        prompt_sha256: str = "",
    ) -> tuple[
        SynthesisOutput,
        Literal["llm", "template_fallback"],
        list[AttemptRecord],
        str,
        str,
    ]:
        """Run Call 2 via LLMRouter with deterministic 0-token template fallback."""
        try:
            result = await self.call_structured(
                "synthesize",
                messages,
                SynthesisOutput,
                ctx,
                max_output_tokens=max_output_tokens,
                prompt_version=prompt_version,
                prompt_sha256=prompt_sha256,
            )
            return (
                result.parsed,
                "llm",
                result.attempts,
                result.provider_id,
                result.model,
            )
        except SynthesisFallbackRequired as exc:
            fallback_output = synthesize_from_templates(approved, positioning, competitor_name)
            return (
                fallback_output,
                "template_fallback",
                exc.attempts,
                "template_synth",
                "deterministic_jinja2",
            )
