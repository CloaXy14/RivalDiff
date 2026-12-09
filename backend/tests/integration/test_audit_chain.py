"""Integration tests for SHA-256 hash-chained Decision Audit Log verification & tamper detection."""

from __future__ import annotations

import json
import subprocess
import sys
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
VERIFY_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "verify_audit.py"


async def _noop_sleep(_seconds: float) -> None:
    return None


def _build_test_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    app_settings = Settings(
        _env_file=None,
        app_env="development",
        groq_api_key="gsk_" + "audit_test_key_001",
        gemini_api_key="AIza" + "SyAuditTestKey002",
        openrouter_api_key="",
        ollama_base_url="",
        database_url=f"sqlite:///{tmp_path / 'audit_chain.db'}",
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
                "prompt_tokens": 980,
                "completion_tokens": 260,
                "completion_tokens_details": {"reasoning_tokens": 15},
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
                "reasoning": ("Checkwise raised monthly per-seat pricing on Team from €8 to €10."),
                "confidence_score": 0.84,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "Could be an A/B pricing test paired with a deeper annual billing discount."
                    ),
                    "alternative_explanation": "ab_test",
                    "evidence_that_would_confirm": (
                        "Re-check Checkwise Team pricing toggle in seven days."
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
                    "Client-facing AI reporting competes directly with Tallyflow weekly summaries."
                ),
                "confidence_score": 0.72,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "Still marked beta and may lack agency-ready client formatting."
                    ),
                    "alternative_explanation": "beta_or_experiment",
                    "evidence_that_would_confirm": (
                        "Check Checkwise product changelog or ask prospects evaluating both tools."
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
                    "Checkwise charges more every time your agency adds a teammate.",
                    "Tallyflow keeps flat €49/month pricing for up to 25 members.",
                ],
                "likely_objection": "Annual billing reduces their effective per-seat price.",
                "objection_response": (
                    "Even with annual terms, growing agencies pay per new seat added."
                ),
                "stance_risk": "Smaller two-person teams may still cost less on per-seat pricing.",
            }
        ],
        "copy_suggestions": [
            {
                "signal_id": "sig_01",
                "placement": "pricing_page",
                "draft_text": "Flat €49/month up to 25 agency members — never pay a per-seat tax.",
                "why_this_supports_stance": "Highlights predictable flat pricing vs seat hikes.",
            }
        ],
        "founder_to_confirm": ["Verify median agency team size across closed-won deals."],
    }


@pytest.mark.asyncio
async def test_audit_chain_end_to_end_cli_verify_and_tamper_detection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert VERIFY_SCRIPT.is_file()
    app = _build_test_app(tmp_path, monkeypatch)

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
            created = await client.post(
                "/api/runs",
                json={"mode": "demo", "scenario_id": "s1_pricing_overhaul"},
            )
            assert created.status_code == 201
            run_id = created.json()["run_id"]

            run_data = (await client.get(f"/api/runs/{run_id}")).json()
            assert run_data["state"] == "AWAITING_HUMAN_REVIEW"

            assert (
                await client.put(
                    f"/api/runs/{run_id}/signals/sig_01/gut",
                    json={"gut_verdict": "threat"},
                )
            ).status_code == 200
            assert (
                await client.put(
                    f"/api/runs/{run_id}/signals/sig_01/decision",
                    json={
                        "verdict": "material_threat",
                        "stance": "counter_position",
                        "rationale": (
                            "Agencies dislike per-seat price rises so flat €49 pricing wins."
                        ),
                        "time_on_signal_ms": 3800,
                    },
                )
            ).status_code == 200

            assert (
                await client.put(
                    f"/api/runs/{run_id}/signals/sig_02/gut",
                    json={"gut_verdict": "unsure"},
                )
            ).status_code == 200
            assert (
                await client.put(
                    f"/api/runs/{run_id}/signals/sig_02/decision",
                    json={
                        "verdict": "needs_more_evidence",
                        "stance": None,
                        "rationale": (
                            "Beta AI reporting may be experimental so monitor before reacting."
                        ),
                        "time_on_signal_ms": 3100,
                    },
                )
            ).status_code == 200

            submit_resp = await client.post(f"/api/runs/{run_id}/decisions/submit")
            assert submit_resp.status_code == 200
            assert submit_resp.json()["state"] == "DECISIONS_SUBMITTED"

            synth_resp = await client.post(f"/api/runs/{run_id}/synthesize")
            assert synth_resp.status_code == 200
            assert synth_resp.json()["state"] == "AWAITING_DRAFT_REVIEW"

            drafts = (await client.get(f"/api/runs/{run_id}")).json()["drafts"]
            assert len(drafts) == 2
            for draft in drafts:
                rev = await client.put(
                    f"/api/runs/{run_id}/drafts/{draft['id']}",
                    json={"review_status": "accepted"},
                )
                assert rev.status_code == 200

            audit_resp = await client.get(f"/api/runs/{run_id}/audit.json")
            assert audit_resp.status_code == 200
            audit_dict = audit_resp.json()

    audit_log = AuditLog.model_validate(audit_dict)
    assert audit_log.state_at_export == "COMPLETED"
    assert audit_log.llm_usage["cost_eur"] == 0.0
    assert audit_log.events[-1].type == "export_generated"

    is_valid, head = verify_audit_chain(audit_log.events)
    assert (is_valid, head) == (True, audit_log.chain_head)

    out_file = tmp_path / "audit.json"
    out_file.write_bytes(audit_resp.content)

    proc = subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), str(out_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert audit_log.chain_head in proc.stdout

    # Mutate exactly 1 character inside an event payload and verify tamper detection fails
    tampered_data = json.loads(out_file.read_text(encoding="utf-8"))
    target_event = next(ev for ev in tampered_data["events"] if ev["type"] == "decision_saved")
    original_rationale = str(target_event["payload"]["rationale"])
    flipped_char = "X" if original_rationale[0] != "X" else "Y"
    target_event["payload"]["rationale"] = flipped_char + original_rationale[1:]

    tampered_file = tmp_path / "audit_tampered.json"
    tampered_file.write_text(json.dumps(tampered_data, ensure_ascii=False), encoding="utf-8")

    tampered_proc = subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), str(tampered_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert tampered_proc.returncode == 1
    assert "hash mismatch" in tampered_proc.stderr
