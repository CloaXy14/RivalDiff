"""End-to-end integration tests for /readyz, scenarios, full S1 lifecycle, replay, and fallback."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.api import routes_runs
from app.core.audit import AuditLog, verify_audit_chain
from app.llm.prompts import render_classify_messages
from app.llm.registry import load_registry
from app.llm.router import LLMRouter
from app.llm.schemas import FounderPositioning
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


def _build_test_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_name: str = "full_demo.db",
    openrouter_key: str = "",
) -> Any:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    app_settings = Settings(
        _env_file=None,
        app_env="development",
        groq_api_key="gsk_" + "fake_shared_groq_secret_123",
        gemini_api_key="AIza" + "FakeSharedGeminiSecret456",
        openrouter_api_key=openrouter_key,
        ollama_base_url="",
        database_url=f"sqlite:///{tmp_path / db_name}",
        enable_chaos=False,
    )
    registry = load_registry(app_settings=app_settings)
    router = LLMRouter(registry, app_settings=app_settings, sleep_fn=_noop_sleep)
    return create_app(
        app_settings=app_settings,
        database_url=app_settings.database_url,
        llm_router=router,
    )


def _groq_json_response(payload: dict[str, Any]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": json.dumps(payload)}}],
            "usage": {
                "prompt_tokens": 1020,
                "completion_tokens": 310,
                "completion_tokens_details": {"reasoning_tokens": 25},
            },
        },
        headers={"x-ratelimit-remaining-tokens": "6500"},
    )


def _s1_call1_payload() -> dict[str, Any]:
    return {
        "signals": [
            {
                "chunk_ids": ["c04"],
                "quote_chunk_id": "c04",
                "change_type": "pricing_shift",
                "severity_estimate": "high",
                "headline": "Team tier price raised from €8 to €10 per user",
                "before_quote": "€8 per user / month",
                "after_quote": "€10 per user / month",
                "source_url": "https://checkwise.example/pricing",
                "section_label": "Simple pricing for teams of every size > Pricing plans > Team",
                "reasoning": (
                    "Checkwise increased Team per-seat pricing by 25 percent from €8 to €10."
                ),
                "confidence_score": 0.85,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "Annual billing discount rose to 25% which partially offsets annual totals."
                    ),
                    "alternative_explanation": "ab_test",
                    "evidence_that_would_confirm": (
                        "Re-check Checkwise Team pricing page in seven days."
                    ),
                },
            },
            {
                "chunk_ids": ["c02"],
                "quote_chunk_id": "c02",
                "change_type": "packaging_change",
                "severity_estimate": "medium",
                "headline": "Free tier user limit reduced from 5 to 3 users",
                "before_quote": "Up to 5 users",
                "after_quote": "Up to 3 users",
                "source_url": "https://checkwise.example/pricing",
                "section_label": "Simple pricing for teams of every size > Pricing plans > Free",
                "reasoning": (
                    "Lowering the free cap pushes small remote teams into paid plans earlier."
                ),
                "confidence_score": 0.71,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "Targets solo trials below our 10 to 50 person agency ICP threshold."
                    ),
                    "alternative_explanation": "different_icp",
                    "evidence_that_would_confirm": (
                        "Ask incoming leads if Checkwise free cap triggered their search."
                    ),
                },
            },
            {
                "chunk_ids": ["c13"],
                "quote_chunk_id": "c13",
                "change_type": "feature_claim",
                "severity_estimate": "high",
                "headline": "AI client reports beta added to Team tier",
                "before_quote": "",
                "after_quote": "AI client reports (beta)",
                "source_url": "https://checkwise.example/pricing",
                "section_label": "Simple pricing for teams of every size > Pricing plans > Team",
                "reasoning": (
                    "Automated client reporting overlaps with Tallyflow weekly agency summaries."
                ),
                "confidence_score": 0.77,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "Feature is labeled beta and may be an early unpolished experiment."
                    ),
                    "alternative_explanation": "beta_or_experiment",
                    "evidence_that_would_confirm": (
                        "Review Checkwise docs or test whether clients can actually open reports."
                    ),
                },
            },
        ],
        "unclassified_chunk_ids": [],
    }


def _s1_call2_payload() -> dict[str, Any]:
    return {
        "battlecard": [
            {
                "signal_id": "sig_01",
                "competitor_move": (
                    "Checkwise raised Team per-seat pricing from €8 to €10 per user."
                ),
                "stance_applied": "counter_position",
                "talk_track": [
                    "Per-seat pricing penalizes growing agencies whenever another member joins.",
                    "Tallyflow stays €49/month flat for up to 25 team members.",
                ],
                "likely_objection": "Annual billing saves 25% on Checkwise.",
                "objection_response": (
                    "Even after annual discounts, seat fees scale up as agencies add staff."
                ),
                "stance_risk": "Very small two-person shops may spend less on per-seat tiers.",
            },
            {
                "signal_id": "sig_03",
                "competitor_move": "Checkwise launched AI client reports (beta) in Team.",
                "stance_applied": "double_down",
                "talk_track": [
                    "Tallyflow focuses exclusively on agency client-ready Friday reporting.",
                    "Ask prospects to compare [FOUNDER TO CONFIRM: live report samples] directly.",
                ],
                "likely_objection": "Checkwise now includes AI client reports in Team.",
                "objection_response": (
                    "Beta general-purpose summaries rarely replace agency-ready client workflows."
                ),
                "stance_risk": "Beta features could mature faster than expected next quarter.",
            },
        ],
        "copy_suggestions": [
            {
                "signal_id": "sig_01",
                "placement": "pricing_page",
                "draft_text": "Flat €49/month for up to 25 people — zero per-seat pricing creep.",
                "why_this_supports_stance": "Contrasts flat pricing against per-seat increases.",
            },
            {
                "signal_id": "sig_03",
                "placement": "hero_subheadline",
                "draft_text": "Client-ready Friday reports built specifically for remote agencies.",
                "why_this_supports_stance": "Doubles down on core agency reporting differentiator.",
            },
        ],
        "founder_to_confirm": ["Gather two agency customer quotes on Friday report quality."],
    }


@pytest.mark.asyncio
async def test_readyz_returns_configured_providers_with_zero_api_keys_leaked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    openrouter_secret = "sk-or-v1-" + "fake_shared_openrouter_789"
    app = _build_test_app(
        tmp_path,
        monkeypatch,
        db_name="readyz.db",
        openrouter_key=openrouter_secret,
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        resp = await client.get("/readyz")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    by_id = {p["id"]: p for p in body["providers"]}
    assert by_id["groq_gpt_oss_120b"]["available"] is True
    assert by_id["gemini_31_flash_lite"]["available"] is True
    assert by_id["gemini_35_flash_lite"]["available"] is True
    assert by_id["groq_qwen3_32b"]["available"] is True
    assert by_id["openrouter_free"]["available"] is True
    assert body["open_circuits"] == {}
    assert body["shared_quota_remaining"]["groq_gpt_oss_120b"] > 0

    raw_text = resp.text
    for leaked in (
        "gsk_" + "fake_shared_groq_secret_123",
        "AIza" + "FakeSharedGeminiSecret456",
        openrouter_secret,
        "gsk_",
        "AIza",
        "sk-or-",
    ):
        assert leaked not in raw_text


@pytest.mark.asyncio
async def test_demo_scenarios_endpoint_lists_all_three_scenarios(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch, db_name="scenarios.db")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        resp = await client.get("/api/demo/scenarios")

    assert resp.status_code == 200
    scenarios = resp.json()["scenarios"]
    assert [s["id"] for s in scenarios] == [
        "s1_pricing_overhaul",
        "s2_enterprise_pivot",
        "s3_noise_only",
    ]


@pytest.mark.asyncio
async def test_full_s1_demo_lifecycle_and_delete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch, db_name="s1_lifecycle.db")
    rationale_1 = "Agencies hate per-seat creep; our flat €49 plan is the real differentiator."
    rationale_2 = "Three free users targets solo freelancers outside our 10-50 agency ICP."
    rationale_3 = "Client-ready reports are our moat so double down on agency workflow proof."

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_URL)
        groq_route.side_effect = [
            _groq_json_response(_s1_call1_payload()),
            _groq_json_response(_s1_call2_payload()),
        ]

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            create_resp = await client.post(
                "/api/runs",
                json={"mode": "demo", "scenario_id": "s1_pricing_overhaul"},
            )
            assert create_resp.status_code == 201
            run_id = create_resp.json()["run_id"]

            gate_run = (await client.get(f"/api/runs/{run_id}")).json()
            assert gate_run["state"] == "AWAITING_HUMAN_REVIEW"
            assert len(gate_run["signals"]) == 3
            assert all(sig["grounded"] for sig in gate_run["signals"])
            assert gate_run["frugality"]["saved_pct_clean"] > 0.0
            assert gate_run["telemetry"]["cost_eur"] == 0.0

            # Flip gut->final on sig_01 so cognitive_metrics tracks the shift
            decisions = [
                ("sig_01", "noise", "material_threat", "counter_position", rationale_1),
                ("sig_02", "noise", "ignore_noise", None, rationale_2),
                ("sig_03", "threat", "material_threat", "double_down", rationale_3),
            ]
            for sid, gut, verdict, stance, rationale in decisions:
                assert (
                    await client.put(
                        f"/api/runs/{run_id}/signals/{sid}/gut",
                        json={"gut_verdict": gut},
                    )
                ).status_code == 200
                assert (
                    await client.put(
                        f"/api/runs/{run_id}/signals/{sid}/decision",
                        json={
                            "verdict": verdict,
                            "stance": stance,
                            "rationale": rationale,
                            "time_on_signal_ms": 4200,
                        },
                    )
                ).status_code == 200

            submit_resp = await client.post(f"/api/runs/{run_id}/decisions/submit")
            assert submit_resp.status_code == 200
            assert submit_resp.json()["state"] == "DECISIONS_SUBMITTED"

            synth_resp = await client.post(f"/api/runs/{run_id}/synthesize")
            assert synth_resp.status_code == 200
            assert synth_resp.json()["state"] == "AWAITING_DRAFT_REVIEW"
            assert synth_resp.json()["drafts_count"] == 4

            pre_review = (await client.get(f"/api/runs/{run_id}")).json()
            drafts = pre_review["drafts"]
            assert all(d["review_status"] == "pending" for d in drafts)
            assert all(d["generator"] == "llm" for d in drafts)

            for idx, draft in enumerate(drafts):
                if idx == 1:
                    payload: dict[str, Any] = {
                        "review_status": "edited",
                        "edited_text": "Flat €49/month up to 25 people — zero seat taxes.",
                    }
                elif idx == 2:
                    payload = {"review_status": "rejected"}
                else:
                    payload = {"review_status": "accepted"}
                rev_resp = await client.put(
                    f"/api/runs/{run_id}/drafts/{draft['id']}",
                    json=payload,
                )
                assert rev_resp.status_code == 200
                expected_state = "COMPLETED" if idx == len(drafts) - 1 else "AWAITING_DRAFT_REVIEW"
                assert rev_resp.json()["run_state"] == expected_state

            completed = (await client.get(f"/api/runs/{run_id}")).json()
            assert completed["state"] == "COMPLETED"
            assert completed["cognitive_metrics"]["gut_final_changed"] == 1
            assert completed["telemetry"]["successful_calls"] == 2
            assert completed["telemetry"]["cost_eur"] == 0.0

            audit_json_resp = await client.get(f"/api/runs/{run_id}/audit.json")
            assert audit_json_resp.status_code == 200
            audit_log = AuditLog.model_validate(audit_json_resp.json())
            assert audit_log.state_at_export == "COMPLETED"
            assert verify_audit_chain(audit_log.events) == (True, audit_log.chain_head)

            audit_md_resp = await client.get(f"/api/runs/{run_id}/audit.md")
            assert audit_md_resp.status_code == 200
            assert "RivalDiff Decision Audit Log" in audit_md_resp.text
            assert "Checkwise" in audit_md_resp.text
            assert "€0.00" in audit_md_resp.text

            battlecard_resp = await client.get(f"/api/runs/{run_id}/battlecard.md")
            assert battlecard_resp.status_code == 200
            assert "RivalDiff Battlecard & Copy Pack" in battlecard_resp.text
            assert "Because you decided:" in battlecard_resp.text
            assert rationale_1 in battlecard_resp.text

            del_resp = await client.delete(f"/api/runs/{run_id}")
            assert del_resp.status_code == 204

            after_del = await client.get(f"/api/runs/{run_id}")
            assert after_del.status_code == 404


@pytest.mark.asyncio
async def test_s1_replay_mode_from_tmp_fixture_and_call2_synthesis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch, db_name="s1_replay.db")
    pos = FounderPositioning(
        product_name="Tallyflow",
        positioning="Async Slack check-ins turned into client progress reports.",
        icp="Operations leads at remote digital agencies.",
        key_differentiator="Flat €49/month agency pricing.",
    )
    _, pver, psha = render_classify_messages(pos, "Checkwise", [])
    replay_file = tmp_path / "replay_call1.json"
    replay_file.write_text(
        json.dumps(
            {
                "recorded_at": "2026-12-09T10:00:00Z",
                "provider": "groq_gpt_oss_120b",
                "model": "openai/gpt-oss-120b",
                "prompt_version": pver,
                "prompt_sha256": psha,
                "usage": {
                    "prompt_tokens": 880,
                    "completion_tokens": 230,
                    "reasoning_tokens": 12,
                },
                "raw_response_text": json.dumps(_s1_call1_payload()),
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(routes_runs, "resolve_demo_replay_path", lambda _sid: replay_file)

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_URL).mock(return_value=_groq_json_response(_s1_call2_payload()))

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            created = await client.post(
                "/api/runs",
                json={"mode": "replay", "scenario_id": "s1_pricing_overhaul"},
            )
            assert created.status_code == 201
            run_id = created.json()["run_id"]

            # Call 1 used the local replay fixture without hitting Groq
            assert not groq_route.called
            gate_data = (await client.get(f"/api/runs/{run_id}")).json()
            assert gate_data["state"] == "AWAITING_HUMAN_REVIEW"
            assert all(sig["replayed"] is True for sig in gate_data["signals"])
            assert gate_data["llm_calls"][0]["replayed"] is True
            assert gate_data["llm_calls"][0]["tokens_source"] == "recorded"

            for sid, verdict, stance in (
                ("sig_01", "material_threat", "counter_position"),
                ("sig_02", "ignore_noise", None),
                ("sig_03", "material_threat", "double_down"),
            ):
                assert (
                    await client.put(
                        f"/api/runs/{run_id}/signals/{sid}/gut",
                        json={"gut_verdict": "threat"},
                    )
                ).status_code == 200
                assert (
                    await client.put(
                        f"/api/runs/{run_id}/signals/{sid}/decision",
                        json={
                            "verdict": verdict,
                            "stance": stance,
                            "rationale": (
                                f"Founder replay review for {sid} grounded in agency pricing."
                            ),
                            "time_on_signal_ms": 3000,
                        },
                    )
                ).status_code == 200

            assert (await client.post(f"/api/runs/{run_id}/decisions/submit")).status_code == 200
            synth = await client.post(f"/api/runs/{run_id}/synthesize")
            assert synth.status_code == 200
            assert synth.json()["state"] == "AWAITING_DRAFT_REVIEW"
            assert groq_route.call_count == 1


@pytest.mark.asyncio
async def test_s1_call2_all_providers_429_triggers_template_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch, db_name="s1_template_fallback.db")

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_URL)
        groq_route.side_effect = [
            _groq_json_response(_s1_call1_payload()),
            httpx.Response(429, headers={"retry-after": "60"}),
            httpx.Response(429, headers={"retry-after": "60"}),
        ]
        mock.post(GEMINI_FLASH_URL).mock(
            return_value=httpx.Response(429, headers={"retry-after": "60"})
        )
        mock.post(GEMINI_FLASH_LITE_URL).mock(
            return_value=httpx.Response(429, headers={"retry-after": "60"})
        )

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            created = await client.post(
                "/api/runs",
                json={"mode": "demo", "scenario_id": "s1_pricing_overhaul"},
            )
            assert created.status_code == 201
            run_id = created.json()["run_id"]

            for sid, verdict, stance in (
                ("sig_01", "material_threat", "counter_position"),
                ("sig_02", "ignore_noise", None),
                ("sig_03", "needs_more_evidence", None),
            ):
                assert (
                    await client.put(
                        f"/api/runs/{run_id}/signals/{sid}/gut",
                        json={"gut_verdict": "unsure"},
                    )
                ).status_code == 200
                assert (
                    await client.put(
                        f"/api/runs/{run_id}/signals/{sid}/decision",
                        json={
                            "verdict": verdict,
                            "stance": stance,
                            "rationale": (
                                f"Evaluating {sid} against Tallyflow flat agency positioning."
                            ),
                            "time_on_signal_ms": 3400,
                        },
                    )
                ).status_code == 200

            assert (await client.post(f"/api/runs/{run_id}/decisions/submit")).status_code == 200

            synth = await client.post(f"/api/runs/{run_id}/synthesize")
            assert synth.status_code == 200
            assert synth.json()["state"] == "AWAITING_DRAFT_REVIEW"
            assert synth.json()["drafts_count"] == 2

            run_data = (await client.get(f"/api/runs/{run_id}")).json()
            assert all(d["generator"] == "template_fallback" for d in run_data["drafts"])
            assert any(ev["type"] == "template_fallback_used" for ev in run_data["events"])
            call2_attempts = [c for c in run_data["llm_calls"] if c["call_no"] == 2]
            assert len(call2_attempts) >= 4
            assert all(c["status"] == "rate_limited" for c in call2_attempts)
            assert run_data["telemetry"]["cost_eur"] == 0.0

            for draft in run_data["drafts"]:
                assert (
                    await client.put(
                        f"/api/runs/{run_id}/drafts/{draft['id']}",
                        json={"review_status": "accepted"},
                    )
                ).status_code == 200

            battlecard_md = await client.get(f"/api/runs/{run_id}/battlecard.md")
            assert battlecard_md.status_code == 200
            assert "template_fallback" in battlecard_md.text


@pytest.mark.asyncio
async def test_s1_zero_material_threats_completes_with_no_action(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch, db_name="s1_no_action.db")

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_URL).mock(return_value=_groq_json_response(_s1_call1_payload()))

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            created = await client.post(
                "/api/runs",
                json={"mode": "demo", "scenario_id": "s1_pricing_overhaul"},
            )
            assert created.status_code == 201
            run_id = created.json()["run_id"]

            for sid, verdict in (
                ("sig_01", "needs_more_evidence"),
                ("sig_02", "ignore_noise"),
                ("sig_03", "needs_more_evidence"),
            ):
                assert (
                    await client.put(
                        f"/api/runs/{run_id}/signals/{sid}/gut",
                        json={"gut_verdict": "noise"},
                    )
                ).status_code == 200
                assert (
                    await client.put(
                        f"/api/runs/{run_id}/signals/{sid}/decision",
                        json={
                            "verdict": verdict,
                            "stance": None,
                            "rationale": (
                                f"Deferring action on {sid} until prospects mention it directly."
                            ),
                            "time_on_signal_ms": 2500,
                        },
                    )
                ).status_code == 200

            assert (await client.post(f"/api/runs/{run_id}/decisions/submit")).status_code == 200

            synth = await client.post(f"/api/runs/{run_id}/synthesize")
            assert synth.status_code == 200
            assert synth.json()["state"] == "COMPLETED_NO_ACTION"
            assert synth.json()["drafts_count"] == 0
            assert groq_route.call_count == 1

            final_data = (await client.get(f"/api/runs/{run_id}")).json()
            assert final_data["state"] == "COMPLETED_NO_ACTION"
            assert final_data["drafts"] == []
            assert final_data["cognitive_metrics"]["verdict_mix"]["material_threat"] == 0

            audit_data = (await client.get(f"/api/runs/{run_id}/audit.json")).json()
            assert audit_data["outputs"] is None
            assert audit_data["state_at_export"] == "COMPLETED_NO_ACTION"
