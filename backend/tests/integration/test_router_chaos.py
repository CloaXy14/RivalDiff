"""Integration tests for LLMRouter retries, 429 fallback, BYOK, chaos, and fallbacks."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
import structlog

from app.core.redaction import configure_logging
from app.diff.engine import DiffChunk
from app.llm.prompts import render_classify_messages, render_synthesize_messages
from app.llm.registry import ByokConfig, load_registry
from app.llm.router import LLMRouter, LLMUnavailableError, RunContext
from app.llm.schemas import (
    ApprovedSignalInput,
    ChangeType,
    ClassificationOutput,
    FounderPositioning,
    Stance,
)
from app.llm.verifier import verify_classification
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


def _test_settings() -> Settings:
    return Settings(
        app_env="development",
        groq_api_key="gsk_shared_test_key",
        gemini_api_key="AIza_shared_test_key",
        openrouter_api_key="",
        ollama_base_url="",
        enable_chaos=True,
    )


def _sample_chunk() -> DiffChunk:
    return DiffChunk(
        chunk_id="c04",
        url="https://checkwise.example/pricing",
        section_label="Pricing > Team",
        kind="price",
        op="modified",
        before_text="€8 per user / month",
        after_text="€10 per user / month",
        score=0.68,
        numeric_delta=True,
        keyword_delta=False,
        keywords_added=[],
        keywords_removed=[],
        material=True,
    )


def _valid_classify_payload(
    *,
    before_quote: str = "€8 per user / month",
    after_quote: str = "€10 per user / month",
    source_url: str = "https://checkwise.example/pricing",
    section_label: str = "Pricing > Team",
) -> dict[str, object]:
    return {
        "signals": [
            {
                "chunk_ids": ["c04"],
                "quote_chunk_id": "c04",
                "change_type": "pricing_shift",
                "severity_estimate": "high",
                "headline": "Team price increased from €8 to €10 per user",
                "before_quote": before_quote,
                "after_quote": after_quote,
                "source_url": source_url,
                "section_label": section_label,
                "reasoning": "Monthly per-seat Team pricing rose by 25 percent.",
                "confidence_score": 0.78,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "Could be a temporary pricing test alongside annual discount adjustments."
                    ),
                    "alternative_explanation": "ab_test",
                    "evidence_that_would_confirm": (
                        "Re-check the monthly and annual toggle in 7 days."
                    ),
                },
            }
        ],
        "unclassified_chunk_ids": [],
    }


def _groq_ok_response(payload_dict: dict[str, object]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": json.dumps(payload_dict)}}],
            "usage": {
                "prompt_tokens": 1100,
                "completion_tokens": 240,
                "completion_tokens_details": {"reasoning_tokens": 40},
            },
        },
        headers={"x-ratelimit-remaining-tokens": "6500"},
    )


def _gemini_ok_response(payload_dict: dict[str, object]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [{"content": {"parts": [{"text": json.dumps(payload_dict)}]}}],
            "usageMetadata": {
                "promptTokenCount": 1150,
                "candidatesTokenCount": 250,
                "thoughtsTokenCount": 0,
            },
        },
    )


def _positioning() -> FounderPositioning:
    return FounderPositioning(
        product_name="Tallyflow",
        positioning="Async Slack check-ins turned into client reports.",
        icp="Operations leads at remote agencies (10-50 people).",
        key_differentiator="Flat €49/month agency pricing.",
    )


def _make_router(reg: object, client: httpx.AsyncClient) -> LLMRouter:
    return LLMRouter(
        reg,  # type: ignore[arg-type]
        app_settings=_test_settings(),
        http_client=client,
        sleep_fn=_noop_sleep,
    )


@pytest.mark.asyncio
async def test_429_fallback() -> None:
    reg = load_registry()
    msgs, pver, psha = render_classify_messages(_positioning(), "Checkwise", [_sample_chunk()])
    payload = _valid_classify_payload()

    with respx.mock(assert_all_called=False) as mock:
        mock.post(GROQ_URL).mock(
            return_value=httpx.Response(429, headers={"retry-after": "30"}, json={"error": "429"})
        )
        mock.post(GEMINI_FLASH_LITE_URL).mock(return_value=_gemini_ok_response(payload))

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            res = await router.call_structured(
                "classify",
                msgs,
                ClassificationOutput,
                RunContext(mode="live"),
                max_output_tokens=2000,
                prompt_version=pver,
                prompt_sha256=psha,
            )

    assert res.provider_id == "gemini_31_flash_lite"
    assert router.breaker.is_open("groq_gpt_oss_120b")
    assert len(res.attempts) == 2
    assert res.attempts[0].status == "rate_limited"
    assert res.attempts[1].status == "ok"


@pytest.mark.asyncio
async def test_429_short_retry() -> None:
    reg = load_registry()
    msgs, pver, psha = render_classify_messages(_positioning(), "Checkwise", [_sample_chunk()])
    payload = _valid_classify_payload()

    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(GROQ_URL)
        route.side_effect = [
            httpx.Response(429, headers={"retry-after": "1"}),
            _groq_ok_response(payload),
        ]

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            res = await router.call_structured(
                "classify",
                msgs,
                ClassificationOutput,
                RunContext(mode="live"),
                max_output_tokens=2000,
                prompt_version=pver,
                prompt_sha256=psha,
            )

    assert res.provider_id == "groq_gpt_oss_120b"
    assert len(res.attempts) == 2
    assert res.attempts[0].status == "rate_limited"
    assert res.attempts[1].status == "ok"


@pytest.mark.asyncio
async def test_timeout_then_5xx() -> None:
    reg = load_registry()
    msgs, pver, psha = render_classify_messages(_positioning(), "Checkwise", [_sample_chunk()])
    payload = _valid_classify_payload()

    with respx.mock(assert_all_called=False) as mock:
        groq_route = mock.post(GROQ_URL)
        groq_route.side_effect = [
            httpx.ReadTimeout("timed out"),
            httpx.Response(503, text="Service unavailable"),
        ]
        mock.post(GEMINI_FLASH_LITE_URL).mock(return_value=_gemini_ok_response(payload))

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            res = await router.call_structured(
                "classify",
                msgs,
                ClassificationOutput,
                RunContext(mode="live"),
                max_output_tokens=2000,
                prompt_version=pver,
                prompt_sha256=psha,
            )

    assert res.provider_id == "gemini_31_flash_lite"
    assert len(res.attempts) == 3
    assert res.attempts[0].status == "timeout_or_5xx"
    assert res.attempts[1].status == "timeout_or_5xx"
    assert res.attempts[2].status == "ok"


@pytest.mark.asyncio
async def test_schema_repair() -> None:
    reg = load_registry()
    msgs, pver, psha = render_classify_messages(_positioning(), "Checkwise", [_sample_chunk()])
    invalid_payload = _valid_classify_payload()
    # Remove mandatory counter_interpretation from first signal
    signals_list = invalid_payload["signals"]
    assert isinstance(signals_list, list)
    del signals_list[0]["counter_interpretation"]
    valid_payload = _valid_classify_payload()

    with respx.mock(assert_all_called=False) as mock:
        groq_route = mock.post(GROQ_URL)
        groq_route.side_effect = [
            _groq_ok_response(invalid_payload),
            _groq_ok_response(valid_payload),
        ]

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            res = await router.call_structured(
                "classify",
                msgs,
                ClassificationOutput,
                RunContext(mode="live"),
                max_output_tokens=2000,
                prompt_version=pver,
                prompt_sha256=psha,
            )

    assert res.provider_id == "groq_gpt_oss_120b"
    assert len(res.attempts) == 2
    assert res.attempts[0].status == "schema_invalid"
    assert res.attempts[0].usage.prompt_tokens == 1100
    assert res.attempts[1].status == "ok"


@pytest.mark.asyncio
async def test_all_exhausted_demo(tmp_path: Path) -> None:
    reg = load_registry()
    msgs, pver, psha = render_classify_messages(_positioning(), "Checkwise", [_sample_chunk()])
    replay_file = tmp_path / "replay_call1.json"
    replay_file.write_text(
        json.dumps(
            {
                "recorded_at": "2026-12-09T10:00:00Z",
                "provider": "groq",
                "model": "openai/gpt-oss-120b",
                "prompt_version": pver,
                "prompt_sha256": psha,
                "usage": {"prompt_tokens": 900, "completion_tokens": 220, "reasoning_tokens": 30},
                "raw_response_text": json.dumps(_valid_classify_payload()),
            }
        ),
        encoding="utf-8",
    )

    with respx.mock(assert_all_called=False) as mock:
        mock.post(GROQ_URL).mock(return_value=httpx.Response(429, headers={"retry-after": "60"}))
        mock.post(GEMINI_FLASH_LITE_URL).mock(
            return_value=httpx.Response(429, headers={"retry-after": "60"})
        )
        mock.post(GEMINI_FLASH_URL).mock(
            return_value=httpx.Response(429, headers={"retry-after": "60"})
        )

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            res = await router.call_structured(
                "classify",
                msgs,
                ClassificationOutput,
                RunContext(mode="demo", replay_path=replay_file),
                max_output_tokens=2000,
                prompt_version=pver,
                prompt_sha256=psha,
            )

    assert res.replayed is True
    verified = verify_classification(res.parsed, [_sample_chunk()])
    assert len(verified.signals) == 1
    assert verified.signals[0].grounded is True


@pytest.mark.asyncio
async def test_all_exhausted_live() -> None:
    reg = load_registry()
    msgs, pver, psha = render_classify_messages(_positioning(), "Checkwise", [_sample_chunk()])

    with respx.mock(assert_all_called=False) as mock:
        mock.post(GROQ_URL).mock(return_value=httpx.Response(429, headers={"retry-after": "45"}))
        mock.post(GEMINI_FLASH_LITE_URL).mock(
            return_value=httpx.Response(429, headers={"retry-after": "20"})
        )
        mock.post(GEMINI_FLASH_URL).mock(
            return_value=httpx.Response(429, headers={"retry-after": "30"})
        )

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            with pytest.raises(LLMUnavailableError) as exc_info:
                await router.call_structured(
                    "classify",
                    msgs,
                    ClassificationOutput,
                    RunContext(mode="live"),
                    max_output_tokens=2000,
                    prompt_version=pver,
                    prompt_sha256=psha,
                )

    assert exc_info.value.retry_after_s == 20


@pytest.mark.asyncio
async def test_byok_first(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    reg = load_registry()
    msgs, pver, psha = render_classify_messages(_positioning(), "Checkwise", [_sample_chunk()])
    payload = _valid_classify_payload()
    secret_byok = "AIzaSyByokSecretKey987654321"  # gitleaks:allow (fake test key)

    with respx.mock(assert_all_called=False) as mock:
        gem_route = mock.post(GEMINI_FLASH_LITE_URL).mock(return_value=_gemini_ok_response(payload))
        groq_route = mock.post(GROQ_URL).mock(return_value=_groq_ok_response(payload))

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            res = await router.call_structured(
                "classify",
                msgs,
                ClassificationOutput,
                RunContext(
                    mode="live",
                    byok=ByokConfig(provider="gemini", api_key=secret_byok),
                ),
                max_output_tokens=2000,
                prompt_version=pver,
                prompt_sha256=psha,
            )

    assert res.provider_id == "gemini_31_flash_lite"
    assert res.is_byok is True
    assert gem_route.called
    assert not groq_route.called
    sent_headers = gem_route.calls[0].request.headers
    assert sent_headers["x-goog-api-key"] == secret_byok

    log = structlog.get_logger("test_byok")
    log.info(
        "router_complete",
        byok_key=secret_byok,
        attempts=[a.model_dump() for a in res.attempts],
    )
    captured = capsys.readouterr()
    assert secret_byok not in captured.out
    assert secret_byok not in captured.err


@pytest.mark.asyncio
async def test_ungrounded_quote() -> None:
    reg = load_registry()
    msgs, pver, psha = render_classify_messages(_positioning(), "Checkwise", [_sample_chunk()])
    payload = _valid_classify_payload(after_quote="Now costs ten euros each month")

    with respx.mock(assert_all_called=False) as mock:
        mock.post(GROQ_URL).mock(return_value=_groq_ok_response(payload))

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            res = await router.call_structured(
                "classify",
                msgs,
                ClassificationOutput,
                RunContext(mode="live"),
                max_output_tokens=2000,
                prompt_version=pver,
                prompt_sha256=psha,
            )

    verified = verify_classification(res.parsed, [_sample_chunk()])
    assert verified.signals[0].grounded is False
    assert verified.signals[0].after_verification == "unverified"


@pytest.mark.asyncio
async def test_provenance_overwrite() -> None:
    reg = load_registry()
    msgs, pver, psha = render_classify_messages(_positioning(), "Checkwise", [_sample_chunk()])
    payload = _valid_classify_payload(
        source_url="https://hallucinated.example/wrong",
        section_label="Fake Section",
    )

    with respx.mock(assert_all_called=False) as mock:
        mock.post(GROQ_URL).mock(return_value=_groq_ok_response(payload))

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            res = await router.call_structured(
                "classify",
                msgs,
                ClassificationOutput,
                RunContext(mode="live"),
                max_output_tokens=2000,
                prompt_version=pver,
                prompt_sha256=psha,
            )

    verified = verify_classification(res.parsed, [_sample_chunk()])
    assert verified.signals[0].source_url == "https://checkwise.example/pricing"
    assert verified.signals[0].section_label == "Pricing > Team"
    assert len(verified.provenance_corrections) == 1


@pytest.mark.asyncio
async def test_chaos_toggle_demo_only() -> None:
    reg = load_registry()
    msgs, pver, psha = render_classify_messages(_positioning(), "Checkwise", [_sample_chunk()])
    payload = _valid_classify_payload()

    with respx.mock(assert_all_called=False) as mock:
        groq_route = mock.post(GROQ_URL).mock(return_value=_groq_ok_response(payload))
        mock.post(GEMINI_FLASH_LITE_URL).mock(return_value=_gemini_ok_response(payload))

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            demo_res = await router.call_structured(
                "classify",
                msgs,
                ClassificationOutput,
                RunContext(mode="demo", chaos_enabled=True),
                max_output_tokens=2000,
                prompt_version=pver,
                prompt_sha256=psha,
            )

        assert demo_res.provider_id == "gemini_31_flash_lite"
        assert demo_res.attempts[0].chaos_injected is True
        assert not groq_route.called

        async with httpx.AsyncClient() as client:
            live_router = _make_router(reg, client)
            live_res = await live_router.call_structured(
                "classify",
                msgs,
                ClassificationOutput,
                RunContext(mode="live", chaos_enabled=True),
                max_output_tokens=2000,
                prompt_version=pver,
                prompt_sha256=psha,
            )

        assert live_res.provider_id == "groq_gpt_oss_120b"
        assert live_res.attempts[0].chaos_injected is False


@pytest.mark.asyncio
async def test_synthesize_all_exhausted_template_fallback() -> None:
    reg = load_registry()
    pos = _positioning()
    approved = [
        ApprovedSignalInput(
            signal_id="sig_01",
            headline="Team price raised from €8 to €10 per user",
            effective_change_type=ChangeType.pricing_shift,
            effective_severity="high",
            before_quote="€8 per user / month",
            after_quote="€10 per user / month",
            source_url="https://checkwise.example/pricing",
            section_label="Pricing > Team",
            verification=("verified_exact", "verified_exact"),
            stance=Stance.counter_position,
            rationale="Agencies dislike per-seat creep so our flat €49 plan wins.",
        )
    ]
    msgs, pver, psha = render_synthesize_messages(pos, "Checkwise", approved)

    with respx.mock(assert_all_called=False) as mock:
        mock.post(GROQ_URL).mock(return_value=httpx.Response(429, headers={"retry-after": "60"}))
        mock.post(GEMINI_FLASH_URL).mock(
            return_value=httpx.Response(429, headers={"retry-after": "60"})
        )
        mock.post(GEMINI_FLASH_LITE_URL).mock(
            return_value=httpx.Response(429, headers={"retry-after": "60"})
        )

        async with httpx.AsyncClient() as client:
            router = _make_router(reg, client)
            (
                output,
                generator,
                attempts,
                prov_id,
                model,
            ) = await router.call_synthesize_with_fallback(
                msgs,
                RunContext(mode="live"),
                approved,
                pos,
                "Checkwise",
                max_output_tokens=2500,
                prompt_version=pver,
                prompt_sha256=psha,
            )

    assert generator == "template_fallback"
    assert prov_id == "template_synth"
    assert model == "deterministic_jinja2"
    assert len(output.battlecard) == 1
    assert output.battlecard[0].stance_applied == Stance.counter_position
    assert len(attempts) >= 3
