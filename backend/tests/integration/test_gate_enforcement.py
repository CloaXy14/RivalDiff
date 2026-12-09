"""Integration tests enforcing the Strategic Stance Gate and server state machine."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.core.state_machine import RunState
from app.db.models import RunRow, utcnow
from app.llm.registry import load_registry
from app.llm.router import LLMRouter
from app.llm.schemas import FounderPositioning
from app.main import create_app
from app.settings import Settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


async def _noop_sleep(_seconds: float) -> None:
    return None


def _build_test_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_name: str = "gate.db",
) -> Any:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    app_settings = Settings(
        _env_file=None,
        app_env="development",
        groq_api_key="gsk_" + "gate_test_key_001",
        gemini_api_key="AIza" + "SyGateTestKey002",
        openrouter_api_key="",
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
                "prompt_tokens": 950,
                "completion_tokens": 280,
                "completion_tokens_details": {"reasoning_tokens": 20},
            },
        },
        headers={"x-ratelimit-remaining-tokens": "6500"},
    )


def _s1_classify_three_signals(*, ungrounded_second: bool = False) -> dict[str, Any]:
    second_after = (
        "Free plan now only allows three collaborators instead of five."
        if ungrounded_second
        else "Up to 3 users"
    )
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
                "confidence_score": 0.82,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "Could be offset by the higher annual billing discount on yearly plans."
                    ),
                    "alternative_explanation": "ab_test",
                    "evidence_that_would_confirm": (
                        "Check monthly and annual pricing again in seven days."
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
                "after_quote": second_after,
                "source_url": "https://checkwise.example/pricing",
                "section_label": "Simple pricing for teams of every size > Pricing plans > Free",
                "reasoning": (
                    "Reducing the Free tier cap pushes small agencies onto paid seats sooner."
                ),
                "confidence_score": 0.74,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "May target solo hobbyists rather than paying 10 to 50 person agencies."
                    ),
                    "alternative_explanation": "different_icp",
                    "evidence_that_would_confirm": (
                        "Ask trial leads whether they hit the free user cap."
                    ),
                },
            },
            {
                "chunk_ids": ["c13"],
                "quote_chunk_id": "c13",
                "change_type": "feature_claim",
                "severity_estimate": "high",
                "headline": "AI client reports beta launched inside Team tier",
                "before_quote": "",
                "after_quote": "AI client reports (beta)",
                "source_url": "https://checkwise.example/pricing",
                "section_label": "Simple pricing for teams of every size > Pricing plans > Team",
                "reasoning": (
                    "Adding automated client reports overlaps directly with agency workflows."
                ),
                "confidence_score": 0.69,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "Marked beta and could be an unpolished experiment without client exports."
                    ),
                    "alternative_explanation": "beta_or_experiment",
                    "evidence_that_would_confirm": (
                        "Inspect Checkwise changelog or ask recent lost deals about beta reports."
                    ),
                },
            },
        ],
        "unclassified_chunk_ids": [],
    }


def _s1_synthesize_sig01() -> dict[str, Any]:
    return {
        "battlecard": [
            {
                "signal_id": "sig_01",
                "competitor_move": (
                    "Checkwise raised Team per-seat pricing from €8 to €10 per user."
                ),
                "stance_applied": "counter_position",
                "talk_track": [
                    "Per-seat increases punish growing agencies adding new collaborators.",
                    "Tallyflow stays flat at €49/month up to 25 team members with no seat tax.",
                ],
                "likely_objection": "Checkwise annual billing still offers a 25% discount.",
                "objection_response": (
                    "Even with annual billing, per-seat fees climb as soon as your agency hires."
                ),
                "stance_risk": (
                    "Flat pricing appeals less if an agency only needs two or three seats."
                ),
            }
        ],
        "copy_suggestions": [
            {
                "signal_id": "sig_01",
                "placement": "pricing_page",
                "draft_text": "Flat €49/month for up to 25 teammates — zero per-seat surprises.",
                "why_this_supports_stance": (
                    "Contrasts predictable agency pricing against seat hikes."
                ),
            }
        ],
        "founder_to_confirm": ["Confirm current average agency seat count across active accounts."],
    }


@pytest.mark.asyncio
async def test_synthesize_returns_409_illegal_transition_from_all_blocked_states(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch, db_name="gate_states.db")
    repo = app.state.repo

    # 1. CREATED state directly via repository
    created_run = repo.create_run(
        RunRow(
            mode="demo",
            scenario_id="s1_pricing_overhaul",
            state=RunState.CREATED.value,
            positioning_json=FounderPositioning(
                product_name="Tallyflow",
                positioning="Async Slack check-ins turned into weekly client progress reports.",
                icp="Operations leads at remote digital agencies.",
                key_differentiator="Flat €49/month agency pricing.",
            ).model_dump_json(),
            competitor_name="Checkwise",
            urls_json=json.dumps(["https://checkwise.example/pricing"]),
            expires_at=utcnow() + timedelta(days=7),
        )
    )

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_URL)
        groq_route.side_effect = [
            _groq_json_response(_s1_classify_three_signals()),  # S1 run A Call 1
            _groq_json_response(_s1_classify_three_signals()),  # S1 run B Call 1
            _groq_json_response(_s1_synthesize_sig01()),  # S1 run B Call 2
        ]

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            # State: CREATED -> 409
            resp_created = await client.post(f"/api/runs/{created_run.id}/synthesize")
            assert resp_created.status_code == 409
            assert resp_created.json()["error"] == "illegal_transition"
            assert resp_created.json()["state"] == "CREATED"

            # 2. NO_MATERIAL_CHANGE via S3 -> 409
            s3_create = await client.post(
                "/api/runs",
                json={"mode": "demo", "scenario_id": "s3_noise_only"},
            )
            assert s3_create.status_code == 201
            s3_id = s3_create.json()["run_id"]
            s3_get = await client.get(f"/api/runs/{s3_id}")
            assert s3_get.json()["state"] == "NO_MATERIAL_CHANGE"

            resp_s3 = await client.post(f"/api/runs/{s3_id}/synthesize")
            assert resp_s3.status_code == 409
            assert resp_s3.json()["error"] == "illegal_transition"
            assert resp_s3.json()["state"] == "NO_MATERIAL_CHANGE"

            # 3. COMPLETED_NO_ACTION (0 Material Threats) -> 409
            run_a = await client.post(
                "/api/runs",
                json={"mode": "demo", "scenario_id": "s1_pricing_overhaul"},
            )
            assert run_a.status_code == 201
            run_a_id = run_a.json()["run_id"]
            for sid in ("sig_01", "sig_02", "sig_03"):
                gut = await client.put(
                    f"/api/runs/{run_a_id}/signals/{sid}/gut",
                    json={"gut_verdict": "noise"},
                )
                assert gut.status_code == 200
                dec = await client.put(
                    f"/api/runs/{run_a_id}/signals/{sid}/decision",
                    json={
                        "verdict": "ignore_noise",
                        "stance": None,
                        "rationale": (
                            f"Dismissing {sid} because our agency buyers do not care here."
                        ),
                        "time_on_signal_ms": 2500,
                    },
                )
                assert dec.status_code == 200
            submit_a = await client.post(f"/api/runs/{run_a_id}/decisions/submit")
            assert submit_a.status_code == 200
            synth_a = await client.post(f"/api/runs/{run_a_id}/synthesize")
            assert synth_a.status_code == 200
            assert synth_a.json()["state"] == "COMPLETED_NO_ACTION"

            resp_no_action = await client.post(f"/api/runs/{run_a_id}/synthesize")
            assert resp_no_action.status_code == 409
            assert resp_no_action.json()["error"] == "illegal_transition"
            assert resp_no_action.json()["state"] == "COMPLETED_NO_ACTION"

            # 4. AWAITING_HUMAN_REVIEW -> 409
            run_b = await client.post(
                "/api/runs",
                json={"mode": "demo", "scenario_id": "s1_pricing_overhaul"},
            )
            assert run_b.status_code == 201
            run_b_id = run_b.json()["run_id"]
            run_b_data = (await client.get(f"/api/runs/{run_b_id}")).json()
            assert run_b_data["state"] == "AWAITING_HUMAN_REVIEW"

            resp_gate = await client.post(f"/api/runs/{run_b_id}/synthesize")
            assert resp_gate.status_code == 409
            assert resp_gate.json()["error"] == "illegal_transition"
            assert resp_gate.json()["state"] == "AWAITING_HUMAN_REVIEW"

            # Advance run_b to AWAITING_DRAFT_REVIEW
            for sid, verdict, stance in (
                ("sig_01", "material_threat", "counter_position"),
                ("sig_02", "ignore_noise", None),
                ("sig_03", "needs_more_evidence", None),
            ):
                assert (
                    await client.put(
                        f"/api/runs/{run_b_id}/signals/{sid}/gut",
                        json={"gut_verdict": "threat"},
                    )
                ).status_code == 200
                assert (
                    await client.put(
                        f"/api/runs/{run_b_id}/signals/{sid}/decision",
                        json={
                            "verdict": verdict,
                            "stance": stance,
                            "rationale": (
                                f"Founder evaluation for {sid} based on our flat agency pricing."
                            ),
                            "time_on_signal_ms": 4000,
                        },
                    )
                ).status_code == 200
            assert (await client.post(f"/api/runs/{run_b_id}/decisions/submit")).status_code == 200
            synth_b = await client.post(f"/api/runs/{run_b_id}/synthesize")
            assert synth_b.status_code == 200
            assert synth_b.json()["state"] == "AWAITING_DRAFT_REVIEW"

            # 5. AWAITING_DRAFT_REVIEW -> 409
            resp_draft_review = await client.post(f"/api/runs/{run_b_id}/synthesize")
            assert resp_draft_review.status_code == 409
            assert resp_draft_review.json()["error"] == "illegal_transition"
            assert resp_draft_review.json()["state"] == "AWAITING_DRAFT_REVIEW"

            # Review all drafts -> COMPLETED
            drafts = (await client.get(f"/api/runs/{run_b_id}")).json()["drafts"]
            assert len(drafts) >= 1
            for draft in drafts:
                rev = await client.put(
                    f"/api/runs/{run_b_id}/drafts/{draft['id']}",
                    json={"review_status": "accepted"},
                )
                assert rev.status_code == 200
            assert (await client.get(f"/api/runs/{run_b_id}")).json()["state"] == "COMPLETED"

            # 6. COMPLETED -> 409
            resp_completed = await client.post(f"/api/runs/{run_b_id}/synthesize")
            assert resp_completed.status_code == 409
            assert resp_completed.json()["error"] == "illegal_transition"
            assert resp_completed.json()["state"] == "COMPLETED"


@pytest.mark.asyncio
async def test_decision_validation_rules_return_422(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch, db_name="gate_422.db")
    call1_payload = _s1_classify_three_signals(ungrounded_second=True)

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        mock.post(GROQ_URL).mock(return_value=_groq_json_response(call1_payload))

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
            run_state = (await client.get(f"/api/runs/{run_id}")).json()
            assert run_state["state"] == "AWAITING_HUMAN_REVIEW"
            signals_by_id = {sig["signal_id"]: sig for sig in run_state["signals"]}
            assert signals_by_id["sig_01"]["grounded"] is True
            assert signals_by_id["sig_02"]["grounded"] is False

            # Generic rationales -> 422
            for generic in ("looks good", "agree", "     looks good     "):
                resp = await client.put(
                    f"/api/runs/{run_id}/signals/sig_01/decision",
                    json={
                        "verdict": "ignore_noise",
                        "stance": None,
                        "rationale": generic,
                        "time_on_signal_ms": 1500,
                    },
                )
                assert resp.status_code == 422

            # <5 words (with >=20 chars) -> 422
            resp_few_words = await client.put(
                f"/api/runs/{run_id}/signals/sig_01/decision",
                json={
                    "verdict": "ignore_noise",
                    "stance": None,
                    "rationale": "Competitor raised monthly prices",
                    "time_on_signal_ms": 1500,
                },
            )
            assert resp_few_words.status_code == 422

            # <20 chars (with >=5 words) -> 422
            resp_short_chars = await client.put(
                f"/api/runs/{run_id}/signals/sig_01/decision",
                json={
                    "verdict": "ignore_noise",
                    "stance": None,
                    "rationale": "This is a big deal",
                    "time_on_signal_ms": 1500,
                },
            )
            assert resp_short_chars.status_code == 422

            # AI-copied rationale (reasoning & counter_interpretation, partial_ratio >= 85) -> 422
            ai_reasoning = signals_by_id["sig_01"]["llm"]["reasoning"]
            ai_counter = signals_by_id["sig_01"]["llm"]["counter_interpretation"][
                "why_you_might_ignore_this"
            ]
            for copied in (ai_reasoning, ai_counter):
                resp_copied = await client.put(
                    f"/api/runs/{run_id}/signals/sig_01/decision",
                    json={
                        "verdict": "material_threat",
                        "stance": "counter_position",
                        "rationale": copied,
                        "time_on_signal_ms": 3000,
                    },
                )
                assert resp_copied.status_code == 422

            # material_threat with stance=None -> 422
            resp_missing_stance = await client.put(
                f"/api/runs/{run_id}/signals/sig_01/decision",
                json={
                    "verdict": "material_threat",
                    "stance": None,
                    "rationale": "Our flat agency pricing protects us from per-seat price hikes.",
                    "time_on_signal_ms": 3000,
                },
            )
            assert resp_missing_stance.status_code == 422

            # ignore_noise with non-None stance -> 422
            resp_extra_stance = await client.put(
                f"/api/runs/{run_id}/signals/sig_01/decision",
                json={
                    "verdict": "ignore_noise",
                    "stance": "ignore",
                    "rationale": "This tier adjustment does not affect agencies using Tallyflow.",
                    "time_on_signal_ms": 3000,
                },
            )
            assert resp_extra_stance.status_code == 422

            # ungrounded signal marked material_threat without manually_verified_quote=True -> 422
            resp_ungrounded = await client.put(
                f"/api/runs/{run_id}/signals/sig_02/decision",
                json={
                    "verdict": "material_threat",
                    "stance": "double_down",
                    "rationale": "Small agencies testing Checkwise will hit the lower free cap.",
                    "manually_verified_quote": False,
                    "time_on_signal_ms": 3500,
                },
            )
            assert resp_ungrounded.status_code == 422

            # Confirm ungrounded signal succeeds when manually_verified_quote=True
            resp_verified = await client.put(
                f"/api/runs/{run_id}/signals/sig_02/decision",
                json={
                    "verdict": "material_threat",
                    "stance": "double_down",
                    "rationale": "Small agencies testing Checkwise will hit the lower free cap.",
                    "manually_verified_quote": True,
                    "time_on_signal_ms": 3500,
                },
            )
            assert resp_verified.status_code == 200
            assert resp_verified.json()["manually_verified_quote"] is True


@pytest.mark.asyncio
async def test_gut_verdict_returns_409_after_decision_is_saved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch, db_name="gate_gut_409.db")

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        mock.post(GROQ_URL).mock(return_value=_groq_json_response(_s1_classify_three_signals()))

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

            # Save gut -> save decision -> attempt to overwrite gut -> 409
            gut_ok = await client.put(
                f"/api/runs/{run_id}/signals/sig_01/gut",
                json={"gut_verdict": "threat"},
            )
            assert gut_ok.status_code == 200

            dec_ok = await client.put(
                f"/api/runs/{run_id}/signals/sig_01/decision",
                json={
                    "verdict": "material_threat",
                    "stance": "counter_position",
                    "rationale": "Agencies dislike per-seat surprises so flat pricing wins.",
                    "time_on_signal_ms": 2000,
                },
            )
            assert dec_ok.status_code == 200

            gut_after = await client.put(
                f"/api/runs/{run_id}/signals/sig_01/gut",
                json={"gut_verdict": "noise"},
            )
            assert gut_after.status_code == 409

            # Save decision first without prior gut -> attempt gut afterward -> 409
            dec_sig2 = await client.put(
                f"/api/runs/{run_id}/signals/sig_02/decision",
                json={
                    "verdict": "ignore_noise",
                    "stance": None,
                    "rationale": "Three free users is irrelevant to our 25-person agency buyers.",
                    "time_on_signal_ms": 2000,
                },
            )
            assert dec_sig2.status_code == 200

            gut_sig2 = await client.put(
                f"/api/runs/{run_id}/signals/sig_02/gut",
                json={"gut_verdict": "unsure"},
            )
            assert gut_sig2.status_code == 409


@pytest.mark.asyncio
async def test_submit_decisions_returns_422_until_all_signals_decided(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch, db_name="gate_submit_422.db")

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        mock.post(GROQ_URL).mock(return_value=_groq_json_response(_s1_classify_three_signals()))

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

            # 0 of 3 decided -> 422
            sub_0 = await client.post(f"/api/runs/{run_id}/decisions/submit")
            assert sub_0.status_code == 422
            assert "0 of 3" in sub_0.json()["detail"]

            # Decide 2 of 3 -> still 422
            for sid in ("sig_01", "sig_02"):
                dec = await client.put(
                    f"/api/runs/{run_id}/signals/{sid}/decision",
                    json={
                        "verdict": "ignore_noise",
                        "stance": None,
                        "rationale": (
                            f"Signal {sid} does not impact remote digital agencies using Tallyflow."
                        ),
                        "time_on_signal_ms": 1800,
                    },
                )
                assert dec.status_code == 200

            sub_2 = await client.post(f"/api/runs/{run_id}/decisions/submit")
            assert sub_2.status_code == 422
            assert "2 of 3" in sub_2.json()["detail"]

            # Decide 3rd -> submit succeeds
            dec_3 = await client.put(
                f"/api/runs/{run_id}/signals/sig_03/decision",
                json={
                    "verdict": "needs_more_evidence",
                    "stance": None,
                    "rationale": (
                        "Wait to see if beta AI client reports graduate into general release."
                    ),
                    "time_on_signal_ms": 2200,
                },
            )
            assert dec_3.status_code == 200

            sub_3 = await client.post(f"/api/runs/{run_id}/decisions/submit")
            assert sub_3.status_code == 200
            assert sub_3.json()["state"] == "DECISIONS_SUBMITTED"
            assert sub_3.json()["decided"] == 3


@pytest.mark.asyncio
async def test_call2_prompt_excludes_non_threat_signals_and_ignores_spoofed_body(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(tmp_path, monkeypatch, db_name="gate_prompt_capture.db")

    rationale_threat = "Agencies dislike per-seat creep so our flat 49 euro plan wins."
    rationale_ignore = "IGNORE_NOISE_MARKER_991 free tier cap stays outside our agency ICP."
    rationale_evidence = "NEEDS_EVIDENCE_MARKER_882 wait until beta reports launch publicly."

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_URL)
        groq_route.side_effect = [
            _groq_json_response(_s1_classify_three_signals()),
            _groq_json_response(_s1_synthesize_sig01()),
        ]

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

            decisions = [
                ("sig_01", "material_threat", "counter_position", rationale_threat),
                ("sig_02", "ignore_noise", None, rationale_ignore),
                ("sig_03", "needs_more_evidence", None, rationale_evidence),
            ]
            for sid, verdict, stance, rationale in decisions:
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
                            "rationale": rationale,
                            "time_on_signal_ms": 3000,
                        },
                    )
                ).status_code == 200

            assert (await client.post(f"/api/runs/{run_id}/decisions/submit")).status_code == 200

            # Attempt to spoof Call 2 via request body overriding signals and stances
            spoofed_payload = {
                "signals": [
                    {
                        "signal_id": "sig_02",
                        "verdict": "material_threat",
                        "stance": "match",
                        "rationale": "SPOOFED_SIG02_RATIONALE",
                    },
                    {
                        "signal_id": "sig_03",
                        "verdict": "material_threat",
                        "stance": "double_down",
                        "rationale": "SPOOFED_SIG03_RATIONALE",
                    },
                ],
                "stance": "ignore",
                "rationale": "SPOOFED_TOP_LEVEL_RATIONALE",
            }
            synth_resp = await client.post(
                f"/api/runs/{run_id}/synthesize",
                json=spoofed_payload,
            )
            assert synth_resp.status_code == 200
            assert synth_resp.json()["state"] == "AWAITING_DRAFT_REVIEW"

            assert len(groq_route.calls) == 2
            call2_body = json.loads(groq_route.calls[1].request.content.decode("utf-8"))
            call2_prompt = "\n".join(msg["content"] for msg in call2_body["messages"])

            assert "sig_01" in call2_prompt
            assert rationale_threat in call2_prompt
            assert "counter_position" in call2_prompt

            assert "sig_02" not in call2_prompt
            assert "sig_03" not in call2_prompt
            assert "IGNORE_NOISE_MARKER_991" not in call2_prompt
            assert "NEEDS_EVIDENCE_MARKER_882" not in call2_prompt
            assert "SPOOFED_SIG02_RATIONALE" not in call2_prompt
            assert "SPOOFED_SIG03_RATIONALE" not in call2_prompt
            assert "SPOOFED_TOP_LEVEL_RATIONALE" not in call2_prompt

            run_data = (await client.get(f"/api/runs/{run_id}")).json()
            draft_signal_ids = {draft["signal_id"] for draft in run_data["drafts"]}
            assert draft_signal_ids == {"sig_01"}
            bc_draft = next(d for d in run_data["drafts"] if d["kind"] == "battlecard")
            assert bc_draft["content"]["founder_stance"] == "counter_position"
            assert bc_draft["content"]["founder_rationale"] == rationale_threat
