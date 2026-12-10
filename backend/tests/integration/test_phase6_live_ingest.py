"""Black-box API and orchestration integration tests for Phase 6 live ingestion."""

from __future__ import annotations

import hashlib
import html
import json
import re
import socket
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.audit import AuditLog, verify_audit_chain
from app.db.models import BaselineRow
from app.llm.registry import load_registry
from app.llm.router import LLMRouter
from app.main import create_app
from app.settings import Settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

_CHUNK_TAG_RE = re.compile(
    r'<diff_chunk id="(?P<id>[^"]+)" url="(?P<url>[^"]+)" '
    r'section="(?P<section>[^"]*)" kind="(?P<kind>[^"]+)" '
    r'op="(?P<op>[^"]+)" materiality="(?P<score>[^"]+)">\s*'
    r"<before>(?P<before>.*?)</before>\s*"
    r"<after>(?P<after>.*?)</after>\s*</diff_chunk>",
    re.DOTALL,
)

_DEFAULT_POSITIONING: dict[str, str] = {
    "product_name": "Tallyflow",
    "positioning": "Async Slack check-ins turned into client progress reports.",
    "icp": "Operations leads at remote digital agencies.",
    "key_differentiator": "Flat €49/month agency pricing.",
}


async def _noop_sleep(_seconds: float) -> None:
    return None


def _build_test_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_name: str,
    dns_resolver: Any | None = None,
    ingest_http_client: httpx.AsyncClient | None = None,
) -> Any:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    app_settings = Settings(
        _env_file=None,
        app_env="development",
        groq_api_key="gsk_" + "phase6_live_ingest_groq_123",
        gemini_api_key="AIza" + "SyPhase6LiveIngestGemini456",
        openrouter_api_key="",
        ollama_base_url="",
        database_url=f"sqlite:///{tmp_path / db_name}",
        enable_chaos=False,
        live_runs_per_ip_per_hour=100,
    )
    registry = load_registry(app_settings=app_settings)
    router = LLMRouter(registry, app_settings=app_settings, sleep_fn=_noop_sleep)
    app = create_app(
        app_settings=app_settings,
        database_url=app_settings.database_url,
        llm_router=router,
    )
    if ingest_http_client is not None:
        app.state.ingest_http_client = ingest_http_client
    if dns_resolver is not None:
        app.state.dns_resolver = dns_resolver
    return app


def _make_dns_resolver(
    mapping: dict[str, str] | None = None,
    *,
    default_ip: str = "93.184.216.34",
) -> Any:
    host_ips = mapping or {}

    def _resolve(host: str, port: int) -> list[tuple[Any, ...]]:
        ip = host_ips.get(host.lower(), default_ip)
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        sockaddr: tuple[Any, ...] = (ip, port, 0, 0) if family == socket.AF_INET6 else (ip, port)
        return [(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", sockaddr)]

    return _resolve


def _groq_json_response(payload: dict[str, Any]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": json.dumps(payload)}}],
            "usage": {
                "prompt_tokens": 900,
                "completion_tokens": 260,
                "completion_tokens_details": {"reasoning_tokens": 15},
            },
        },
        headers={"x-ratelimit-remaining-tokens": "6500"},
    )


def _groq_classify_or_synth(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content.decode("utf-8"))
    user_msg = "\n".join(msg["content"] for msg in body["messages"] if msg["role"] == "user")
    if "<diff_chunks" not in user_msg:
        return _groq_json_response(_synth_for_sig01())
    matches = list(_CHUNK_TAG_RE.finditer(user_msg))
    assert matches, "Expected at least one <diff_chunk> in Call 1 prompt"
    first = matches[0]
    chunk_id = html.unescape(first.group("id"))
    url = html.unescape(first.group("url"))
    section = html.unescape(first.group("section"))[:120] or "Pricing"
    before_q = html.unescape(first.group("before"))[:240]
    after_q = html.unescape(first.group("after"))[:240]
    if not before_q and not after_q:
        after_q = "Updated pricing plan"
    other_ids = [html.unescape(m.group("id")) for m in matches[1:]]

    payload = {
        "signals": [
            {
                "chunk_ids": [chunk_id],
                "quote_chunk_id": chunk_id,
                "change_type": "pricing_shift",
                "severity_estimate": "high",
                "headline": "Competitor updated commercial pricing or packaging",
                "before_quote": before_q,
                "after_quote": after_q,
                "source_url": url,
                "section_label": section,
                "reasoning": (
                    "The competitor changed a commercial pricing or packaging block directly "
                    "affecting our target agency buyers."
                ),
                "confidence_score": 0.84,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "Could be a short-lived packaging experiment or regional price test."
                    ),
                    "alternative_explanation": "ab_test",
                    "evidence_that_would_confirm": (
                        "Re-check competitor pricing page in seven days for persistence."
                    ),
                },
            }
        ],
        "unclassified_chunk_ids": other_ids,
    }
    return _groq_json_response(payload)


def _synth_for_sig01() -> dict[str, Any]:
    return {
        "battlecard": [
            {
                "signal_id": "sig_01",
                "competitor_move": "Competitor updated Team tier pricing and packaging.",
                "stance_applied": "counter_position",
                "talk_track": [
                    "Highlight predictable flat €49/month agency pricing with zero seat creep.",
                    "Ask prospects to compare total monthly team spend before renewing.",
                ],
                "likely_objection": "Competitor still offers annual billing discounts.",
                "objection_response": (
                    "Even with annual discounts, per-tier price increases raise agency costs."
                ),
                "stance_risk": "Smaller solo teams may compare entry-level plans closely.",
            }
        ],
        "copy_suggestions": [
            {
                "signal_id": "sig_01",
                "placement": "pricing_page",
                "draft_text": (
                    "Flat €49/month for agencies — predictable billing with no surprises."
                ),
                "why_this_supports_stance": (
                    "Contrasts predictable flat pricing against competitor hikes."
                ),
            }
        ],
        "founder_to_confirm": ["Verify average team seat count with two active agency accounts."],
    }


def _rich_pricing_html(
    *,
    lang: str = "en",
    team_price: str = "€29 per user / month",
    extra_bullets: list[str] | None = None,
    include_pii: bool = False,
) -> str:
    pii_block = (
        "<p>Contact our sales lead at jane.doe@acme-corp.example or call +33 6 12 34 56 78 "
        "or reach @acme_founder on X for custom quotes.</p>"
        if include_pii
        else ""
    )
    bullets_html = "".join(f"<li>{item}</li>" for item in (extra_bullets or []))
    return (
        f'<!DOCTYPE html><html lang="{lang}"><head><title>Acme Pricing</title></head><body>'
        "<main>"
        "<h1>Simple pricing for modern product teams</h1>"
        "<section><h2>Starter</h2>"
        "<div class='price'>€9 per user / month</div>"
        "<p>Built for small early-stage teams validating customer workflows each week.</p>"
        "<ul>"
        "<li>Up to 5 shared project workspaces</li>"
        "<li>Weekly email summaries for stakeholders</li>"
        "<li>Standard CSV export and audit history</li>"
        "</ul>"
        "</section>"
        "<section><h2>Team</h2>"
        f"<div class='price'>{team_price}</div>"
        "<p>Designed for scaling agencies managing multiple client retainers simultaneously.</p>"
        "<ul>"
        "<li>Unlimited active client workspaces and templates</li>"
        "<li>Automated Friday progress digests in Slack</li>"
        "<li>Role-based permissions and workspace analytics</li>"
        f"{bullets_html}"
        "</ul>"
        "</section>"
        f"{pii_block}"
        "</main></body></html>"
    )


def _live_payload(
    urls: list[str],
    *,
    baseline_source: str = "stored",
    pasted: dict[str, Any] | None = None,
    competitor_name: str = "Acme Corp",
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "mode": "live",
        "positioning": _DEFAULT_POSITIONING,
        "competitor_name": competitor_name,
        "urls": urls,
        "baseline_source": baseline_source,
    }
    if pasted is not None:
        payload["pasted"] = pasted
    return payload


def test_live_first_run_saves_scrubbed_baseline_and_subsequent_run_opens_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target_url = "https://acme.example/pricing"
    ingest_client = httpx.AsyncClient(follow_redirects=False, cookies=None)
    app = _build_test_app(
        tmp_path,
        monkeypatch,
        db_name="live_baseline_and_diff.db",
        dns_resolver=_make_dns_resolver({"acme.example": "93.184.216.34"}),
        ingest_http_client=ingest_client,
    )

    t_minus_1_html = _rich_pricing_html(team_price="€29 per user / month", include_pii=True)
    t0_html = _rich_pricing_html(
        team_price="€39 per user / month",
        extra_bullets=["AI client reports (beta) included for agencies"],
        include_pii=False,
    )

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        robots_route = mock.get("https://acme.example/robots.txt").mock(
            return_value=httpx.Response(
                200,
                text="User-agent: *\nAllow: /\n",
                headers={"content-type": "text/plain"},
            )
        )
        page_route = mock.get(target_url)
        page_route.side_effect = [
            httpx.Response(200, text=t_minus_1_html, headers={"content-type": "text/html"}),
            httpx.Response(200, text=t0_html, headers={"content-type": "text/html"}),
        ]
        mock.post(GROQ_URL).mock(side_effect=_groq_classify_or_synth)

        with TestClient(app) as client:
            # --- Run 1: First-ever live fetch -> BASELINE_SAVED ---
            create_1 = client.post("/api/runs", json=_live_payload([target_url]))
            assert create_1.status_code == 201
            run1_id = create_1.json()["run_id"]

            run1_resp = client.get(f"/api/runs/{run1_id}")
            assert run1_resp.status_code == 200
            run1 = run1_resp.json()
            assert run1["state"] == "BASELINE_SAVED"
            assert run1["llm_calls"] == []
            assert len(run1["snapshots"]) == 1
            snap1 = run1["snapshots"][0]
            assert snap1["role"] == "t0"
            assert snap1["source"] == "live_fetch"
            assert snap1["http_status"] == 200
            assert snap1["robots_allowed"] is True

            # Verify raw PII never persisted or leaked in API/audit responses
            raw_pii = ("jane.doe@acme-corp.example", "+33 6 12 34 56 78", "@acme_founder")
            for secret_pii in raw_pii:
                assert secret_pii not in run1_resp.text

            blocks_blob = json.dumps(snap1["blocks"])
            assert "[REDACTED_EMAIL]" in blocks_blob
            assert "[REDACTED_PHONE]" in blocks_blob
            assert "[REDACTED_HANDLE]" in blocks_blob

            # Verify audit events: robots_checked, pii_redacted (counts only), snapshot_captured
            event_types = [ev["type"] for ev in run1["events"]]
            assert "robots_checked" in event_types
            assert "pii_redacted" in event_types
            assert "snapshot_captured" in event_types

            robots_ev = next(ev for ev in run1["events"] if ev["type"] == "robots_checked")
            assert robots_ev["payload"]["allowed"] is True
            assert robots_ev["payload"]["status_code"] == 200

            pii_ev = next(ev for ev in run1["events"] if ev["type"] == "pii_redacted")
            assert pii_ev["payload"]["emails"] >= 1
            assert pii_ev["payload"]["phones"] >= 1
            assert pii_ev["payload"]["handles"] >= 1
            assert pii_ev["payload"]["total"] >= 3
            for secret_pii in raw_pii:
                assert secret_pii not in json.dumps(pii_ev)

            # Verify baselines table stores scrubbed baseline pointer
            expected_hash = hashlib.sha256(target_url.encode("utf-8")).hexdigest()
            with Session(app.state.repo.engine) as session:
                baseline = session.exec(
                    select(BaselineRow).where(BaselineRow.url_hash == expected_hash)
                ).first()
                assert baseline is not None
                assert baseline.url == target_url
                assert baseline.snapshot_id == snap1["id"]

            audit1_resp = client.get(f"/api/runs/{run1_id}/audit.json")
            assert audit1_resp.status_code == 200
            for secret_pii in raw_pii:
                assert secret_pii not in audit1_resp.text
            audit1 = AuditLog.model_validate(audit1_resp.json())
            assert verify_audit_chain(audit1.events) == (True, audit1.chain_head)

            # Verify RFC 9309 User-Agent & zero Cookie headers on outbound requests
            assert robots_route.called
            assert page_route.call_count == 1
            for call in list(robots_route.calls) + list(page_route.calls):
                lower_headers = {k.lower(): v for k, v in call.request.headers.items()}
                assert "cookie" not in lower_headers
                assert lower_headers.get("user-agent", "").startswith("RivalDiffBot/1.0")

            # --- Run 2: Matching canonical URL loads stored_baseline -> AWAITING_HUMAN_REVIEW ---
            create_2 = client.post(
                "/api/runs",
                json=_live_payload(["https://ACME.EXAMPLE:443/pricing#compare"]),
            )
            assert create_2.status_code == 201
            run2_id = create_2.json()["run_id"]

            run2 = client.get(f"/api/runs/{run2_id}").json()
            assert run2["state"] == "AWAITING_HUMAN_REVIEW"
            assert {s["role"]: s["source"] for s in run2["snapshots"]} == {
                "t_minus_1": "stored_baseline",
                "t0": "live_fetch",
            }
            assert run2["diff"]["short_circuit"] is False
            assert len(run2["diff"]["material_chunk_ids"]) >= 1
            assert len(run2["signals"]) >= 1
            assert all(sig["grounded"] is True for sig in run2["signals"])

            # Gate enforcement: HTTP 409 before decisions, 200 after submit
            blocked_synth = client.post(f"/api/runs/{run2_id}/synthesize")
            assert blocked_synth.status_code == 409
            assert blocked_synth.json()["error"] == "illegal_transition"
            assert blocked_synth.json()["state"] == "AWAITING_HUMAN_REVIEW"

            for sig in run2["signals"]:
                sid = sig["signal_id"]
                assert (
                    client.put(
                        f"/api/runs/{run2_id}/signals/{sid}/gut",
                        json={"gut_verdict": "threat"},
                    ).status_code
                    == 200
                )
                assert (
                    client.put(
                        f"/api/runs/{run2_id}/signals/{sid}/decision",
                        json={
                            "verdict": "material_threat",
                            "stance": "counter_position",
                            "rationale": (
                                "Agencies resist per-seat increases so flat €49 pricing wins deals."
                            ),
                            "time_on_signal_ms": 3100,
                        },
                    ).status_code
                    == 200
                )

            submit_resp = client.post(f"/api/runs/{run2_id}/decisions/submit")
            assert submit_resp.status_code == 200
            assert submit_resp.json()["state"] == "DECISIONS_SUBMITTED"

            synth_resp = client.post(f"/api/runs/{run2_id}/synthesize")
            assert synth_resp.status_code == 200
            assert synth_resp.json()["state"] == "AWAITING_DRAFT_REVIEW"


def test_pasted_both_and_pasted_t_minus_1_with_blank_t0_live_fetch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pasted_url = "https://pasted-only.example/pricing"
    hybrid_url = "https://hybrid-live.example/pricing"
    ingest_client = httpx.AsyncClient(follow_redirects=False, cookies=None)
    app = _build_test_app(
        tmp_path,
        monkeypatch,
        db_name="pasted_modes.db",
        dns_resolver=_make_dns_resolver(
            {
                "pasted-only.example": "93.184.216.34",
                "hybrid-live.example": "93.184.216.34",
            }
        ),
        ingest_http_client=ingest_client,
    )

    pasted_t_minus_1_text = "\n".join(
        [
            "Simple pricing for agencies",
            "Starter",
            "€12 per user / month",
            "- Up to 5 projects",
            "- Weekly digests",
            "Team",
            "€25 per user / month",
            "- Unlimited projects",
            "Contact sales@pasted-only.example for enterprise volume discounts.",
        ]
    )
    pasted_t0_text = "\n".join(
        [
            "Simple pricing for agencies",
            "Starter",
            "€12 per user / month",
            "- Up to 5 projects",
            "- Weekly digests",
            "Team",
            "€35 per user / month",
            "- Unlimited projects",
            "- AI client reports included",
        ]
    )

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        pasted_robots = mock.get("https://pasted-only.example/robots.txt").mock(
            return_value=httpx.Response(200, text="User-agent: *\nAllow: /\n")
        )
        pasted_page = mock.get(pasted_url).mock(
            return_value=httpx.Response(200, text=_rich_pricing_html())
        )
        hybrid_robots = mock.get("https://hybrid-live.example/robots.txt").mock(
            return_value=httpx.Response(404, text="Not Found")
        )
        hybrid_page = mock.get(hybrid_url).mock(
            return_value=httpx.Response(
                200,
                text=_rich_pricing_html(team_price="€45 per user / month"),
                headers={"content-type": "text/html"},
            )
        )
        mock.post(GROQ_URL).mock(side_effect=_groq_classify_or_synth)

        with TestClient(app) as client:
            # 1. Both t_minus_1 and t0 pasted -> zero network fetches to target host
            resp_both = client.post(
                "/api/runs",
                json=_live_payload(
                    [pasted_url],
                    baseline_source="pasted",
                    pasted={
                        pasted_url: {
                            "t_minus_1": pasted_t_minus_1_text,
                            "t0": pasted_t0_text,
                        }
                    },
                ),
            )
            assert resp_both.status_code == 201
            both_id = resp_both.json()["run_id"]
            both_data = client.get(f"/api/runs/{both_id}").json()

            assert both_data["state"] == "AWAITING_HUMAN_REVIEW"
            assert not pasted_robots.called
            assert not pasted_page.called
            assert {s["role"]: s["source"] for s in both_data["snapshots"]} == {
                "t_minus_1": "pasted",
                "t0": "pasted",
            }
            assert "sales@pasted-only.example" not in json.dumps(both_data)
            assert any(ev["type"] == "pii_redacted" for ev in both_data["events"])

            # 2. t_minus_1 pasted with blank t0 -> live fetch for t0 (and 404 robots allows fetch)
            resp_hybrid = client.post(
                "/api/runs",
                json=_live_payload(
                    [hybrid_url],
                    baseline_source="pasted",
                    pasted={
                        hybrid_url: {
                            "t_minus_1": _rich_pricing_html(team_price="€25 per user / month"),
                            "t0": "   \n\t  ",
                        }
                    },
                ),
            )
            assert resp_hybrid.status_code == 201
            hybrid_id = resp_hybrid.json()["run_id"]
            hybrid_data = client.get(f"/api/runs/{hybrid_id}").json()

            assert hybrid_data["state"] == "AWAITING_HUMAN_REVIEW"
            assert hybrid_robots.called
            assert hybrid_page.called
            assert {s["role"]: s["source"] for s in hybrid_data["snapshots"]} == {
                "t_minus_1": "pasted",
                "t0": "live_fetch",
            }


def test_create_run_live_validation_rejects_oversize_pasted_wayback_duplicates_and_denylist(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_test_app(
        tmp_path,
        monkeypatch,
        db_name="live_422_validation.db",
        dns_resolver=_make_dns_resolver(),
    )
    valid_url = "https://acme.example/pricing"

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()

        with TestClient(app) as client:
            # Pasted payload > 200 KB (204,800 UTF-8 bytes), including multi-byte UTF-8 test
            over_ascii = "a" * 204_801
            over_utf8 = "é" * 102_401  # 204,802 UTF-8 bytes (< 204,800 chars)
            for field, payload_text in (
                ("t_minus_1", over_ascii),
                ("t0", over_ascii),
                ("t_minus_1", over_utf8),
            ):
                resp = client.post(
                    "/api/runs",
                    json=_live_payload(
                        [valid_url],
                        baseline_source="pasted",
                        pasted={valid_url: {field: payload_text}},
                    ),
                )
                assert resp.status_code == 422

            # Empty / whitespace-only pasted fields -> 422
            for bad_pasted in (
                None,
                {},
                {valid_url: {"t_minus_1": "   ", "t0": ""}},
            ):
                resp = client.post(
                    "/api/runs",
                    json=_live_payload(
                        [valid_url],
                        baseline_source="pasted",
                        pasted=bad_pasted,
                    ),
                )
                assert resp.status_code == 422

            # Wayback guard -> 422
            resp_wayback = client.post(
                "/api/runs",
                json=_live_payload([valid_url], baseline_source="wayback"),
            )
            assert resp_wayback.status_code == 422

            # Duplicate canonical URLs -> 422
            resp_dup = client.post(
                "/api/runs",
                json=_live_payload(
                    [
                        "https://acme.example/pricing",
                        "https://ACME.EXAMPLE:443/pricing#section",
                    ]
                ),
            )
            assert resp_dup.status_code == 422

            # Denylist domains/paths and static SSRF targets -> 422
            rejected_urls = [
                "https://linkedin.com/company/acme",
                "https://x.com/acme",
                "https://acme.example/team",
                "https://acme.example/careers",
                "https://acme.example/author/jane",
                "https://github.com/torvalds",
                "http://127.0.0.1/pricing",
                "http://localhost/pricing",
                "http://169.254.169.254/latest/meta-data/",
                "ftp://acme.example/pricing",
                "https://user:pass@acme.example/pricing",
                "https://acme.example:8443/pricing",
            ]
            for bad_url in rejected_urls:
                resp_bad = client.post("/api/runs", json=_live_payload([bad_url]))
                assert resp_bad.status_code == 422, f"Expected 422 for {bad_url}"


def test_spa_low_content_populates_errors_and_does_not_save_baseline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spa_url = "https://spa-shell.example/pricing"
    ingest_client = httpx.AsyncClient(follow_redirects=False, cookies=None)
    app = _build_test_app(
        tmp_path,
        monkeypatch,
        db_name="spa_low_content.db",
        dns_resolver=_make_dns_resolver({"spa-shell.example": "93.184.216.34"}),
        ingest_http_client=ingest_client,
    )

    spa_html = (
        "<!DOCTYPE html><html><head><title>Acme</title></head><body>"
        '<div id="root"></div><script src="/bundle.js"></script>'
        "<noscript>Enable JavaScript to view pricing.</noscript>"
        "<p>Loading Acme pricing...</p>"
        "</body></html>"
    )

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        mock.get("https://spa-shell.example/robots.txt").mock(
            return_value=httpx.Response(200, text="User-agent: *\nAllow: /\n")
        )
        mock.get(spa_url).mock(
            return_value=httpx.Response(200, text=spa_html, headers={"content-type": "text/html"})
        )
        groq_route = mock.post(GROQ_URL).mock(return_value=httpx.Response(500))

        with TestClient(app) as client:
            create_resp = client.post("/api/runs", json=_live_payload([spa_url]))
            assert create_resp.status_code == 201
            run_id = create_resp.json()["run_id"]

            run_data = client.get(f"/api/runs/{run_id}").json()
            assert run_data["state"] == "FAILED"
            assert not groq_route.called
            assert run_data["diff"]["low_content_urls"] == [spa_url]
            assert any(
                err["url"] == spa_url and err["code"] == "LOW_CONTENT"
                for err in run_data["diff"]["ingest_errors"]
            )

            expected_hash = hashlib.sha256(spa_url.encode("utf-8")).hexdigest()
            with Session(app.state.repo.engine) as session:
                baseline = session.exec(
                    select(BaselineRow).where(BaselineRow.url_hash == expected_hash)
                ).first()
                assert baseline is None


def test_redesign_warning_promo_keywords_and_non_english_lang_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    de_url = "https://acme-de.example/preise"
    ingest_client = httpx.AsyncClient(follow_redirects=False, cookies=None)
    app = _build_test_app(
        tmp_path,
        monkeypatch,
        db_name="redesign_promo_lang.db",
        dns_resolver=_make_dns_resolver({"acme-de.example": "93.184.216.34"}),
        ingest_http_client=ingest_client,
    )

    # 45 distinct material additions (headings + prices + promo line) in T0
    before_html = (
        '<!DOCTYPE html><html lang="de"><body>'
        "<h1>Acme Preise für Teams</h1>"
        "<div class='price'>€15 pro Benutzer</div>"
        "<p>Einfache Preispläne für kleine Teams und Agenturen in Europa.</p>"
        "<ul>"
        "<li>Bis zu drei aktive Projekte</li>"
        "<li>Wöchentliche E-Mail-Zusammenfassung</li>"
        "<li>Standard-Export als CSV-Datei</li>"
        "<li>Support per E-Mail an Werktagen</li>"
        "<li>Grundlegende Berechtigungen für Mitglieder</li>"
        "</ul>"
        "</body></html>"
    )
    added_sections = []
    for idx in range(1, 45):
        added_sections.append(
            f"<section><h3>Paketmodul Nummer {idx:02d}</h3>"
            f"<div class='price'>€{100 + idx} monatlich</div></section>"
        )
    promo_section = (
        "<section><h3>Sonderangebot</h3>"
        "<div class='price'>Limited time Black Friday promo: €49 pro Team</div></section>"
    )
    after_html = (
        '<!DOCTYPE html><html lang="de"><body>'
        "<h1>Acme Preise für Teams</h1>"
        "<div class='price'>€15 pro Benutzer</div>"
        "<p>Einfache Preispläne für kleine Teams und Agenturen in Europa.</p>"
        + "".join(added_sections)
        + promo_section
        + "</body></html>"
    )

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        mock.get("https://acme-de.example/robots.txt").mock(
            return_value=httpx.Response(200, text="User-agent: *\nAllow: /\n")
        )
        mock.get(de_url).mock(
            return_value=httpx.Response(200, text=after_html, headers={"content-type": "text/html"})
        )
        mock.post(GROQ_URL).mock(side_effect=_groq_classify_or_synth)

        with TestClient(app) as client:
            resp = client.post(
                "/api/runs",
                json=_live_payload(
                    [de_url],
                    baseline_source="pasted",
                    pasted={de_url: {"t_minus_1": before_html, "t0": None}},
                ),
            )
            assert resp.status_code == 201
            run_id = resp.json()["run_id"]

            run_data = client.get(f"/api/runs/{run_id}").json()
            assert run_data["state"] == "AWAITING_HUMAN_REVIEW"
            diff = run_data["diff"]

            assert len(diff["material_chunk_ids"]) > 40
            assert diff["redesign_warning"] is True
            assert len(diff["overflow_chunk_ids"]) > 0
            assert len(diff["promo_chunk_ids"]) >= 1
            promo_chunks = [
                c for c in diff["chunks"] if c["chunk_id"] in set(diff["promo_chunk_ids"])
            ]
            assert any(
                "black friday" in c["after_text"].casefold()
                or "promo" in c["after_text"].casefold()
                for c in promo_chunks
            )
            assert diff["snapshot_langs"] == {de_url: "de"}
            assert diff["non_english_langs"] == {de_url: "de"}


def test_ssrf_redirect_hop_robots_5xx_and_bot_wall_fail_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ingest_client = httpx.AsyncClient(follow_redirects=False, cookies=None)
    app = _build_test_app(
        tmp_path,
        monkeypatch,
        db_name="live_failure_paths.db",
        dns_resolver=_make_dns_resolver(
            {
                "redirect-hop.example": "93.184.216.34",
                "internal-meta.example": "169.254.169.254",
                "robots-down.example": "93.184.216.34",
                "wall-403.example": "93.184.216.34",
                "wall-200.example": "93.184.216.34",
            }
        ),
        ingest_http_client=ingest_client,
    )

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()

        # 1. SSRF on redirect hop
        mock.get("https://redirect-hop.example/robots.txt").mock(
            return_value=httpx.Response(200, text="User-agent: *\nAllow: /\n")
        )
        mock.get("https://redirect-hop.example/pricing").mock(
            return_value=httpx.Response(
                302,
                headers={"location": "https://internal-meta.example/latest/meta-data/"},
            )
        )
        ssrf_target_route = mock.get("https://internal-meta.example/latest/meta-data/").mock(
            return_value=httpx.Response(200, text="ami-id")
        )

        # 2. robots.txt 503 -> disallow without hitting page
        mock.get("https://robots-down.example/robots.txt").mock(
            return_value=httpx.Response(503, text="Upstream Unavailable")
        )
        robots_down_page = mock.get("https://robots-down.example/pricing").mock(
            return_value=httpx.Response(200, text=_rich_pricing_html())
        )

        # 3a. BOT_WALL 403 -> stop immediately without retry
        mock.get("https://wall-403.example/robots.txt").mock(
            return_value=httpx.Response(200, text="User-agent: *\nAllow: /\n")
        )
        wall_403_page = mock.get("https://wall-403.example/pricing").mock(
            return_value=httpx.Response(
                403,
                text="<html><title>Just a moment...</title><body>cf-chl</body></html>",
                headers={"content-type": "text/html", "cf-mitigated": "challenge"},
            )
        )

        # 3b. BOT_WALL 200 unambiguous challenge interstitial
        mock.get("https://wall-200.example/robots.txt").mock(
            return_value=httpx.Response(200, text="User-agent: *\nAllow: /\n")
        )
        wall_200_page = mock.get("https://wall-200.example/pricing").mock(
            return_value=httpx.Response(
                200,
                text=(
                    "<html><head><title>Just a moment...</title></head>"
                    "<body>Enable JavaScript and cookies to continue _cf_chl_opt</body></html>"
                ),
                headers={"content-type": "text/html"},
            )
        )

        with TestClient(app) as client:
            # SSRF redirect hop
            r_ssrf = client.post(
                "/api/runs",
                json=_live_payload(["https://redirect-hop.example/pricing"]),
            )
            assert r_ssrf.status_code == 201
            ssrf_data = client.get(f"/api/runs/{r_ssrf.json()['run_id']}").json()
            assert ssrf_data["state"] == "FAILED"
            assert ssrf_data["error_message"]
            assert not ssrf_target_route.called
            assert any(err["code"] == "SSRF_BLOCKED" for err in ssrf_data["diff"]["ingest_errors"])

            # robots.txt 5xx disallow
            r_rob = client.post(
                "/api/runs",
                json=_live_payload(["https://robots-down.example/pricing"]),
            )
            assert r_rob.status_code == 201
            rob_data = client.get(f"/api/runs/{r_rob.json()['run_id']}").json()
            assert rob_data["state"] == "FAILED"
            assert not robots_down_page.called
            assert rob_data["diff"]["robots_blocked_urls"] == [
                "https://robots-down.example/pricing"
            ]
            assert any(
                err["code"] == "ROBOTS_DISALLOWED" for err in rob_data["diff"]["ingest_errors"]
            )
            rob_ev = next(ev for ev in rob_data["events"] if ev["type"] == "robots_checked")
            assert rob_ev["payload"]["allowed"] is False
            assert rob_ev["payload"]["status_code"] == 503

            # BOT_WALL 403
            r_w403 = client.post(
                "/api/runs",
                json=_live_payload(["https://wall-403.example/pricing"]),
            )
            assert r_w403.status_code == 201
            w403_data = client.get(f"/api/runs/{r_w403.json()['run_id']}").json()
            assert w403_data["state"] == "FAILED"
            assert wall_403_page.call_count == 1
            assert w403_data["diff"]["bot_wall_urls"] == ["https://wall-403.example/pricing"]
            assert any(err["code"] == "BOT_WALL" for err in w403_data["diff"]["ingest_errors"])

            # BOT_WALL 200 interstitial
            r_w200 = client.post(
                "/api/runs",
                json=_live_payload(["https://wall-200.example/pricing"]),
            )
            assert r_w200.status_code == 201
            w200_data = client.get(f"/api/runs/{r_w200.json()['run_id']}").json()
            assert w200_data["state"] == "FAILED"
            assert wall_200_page.call_count == 1
            assert w200_data["diff"]["bot_wall_urls"] == ["https://wall-200.example/pricing"]
            assert any(err["code"] == "BOT_WALL" for err in w200_data["diff"]["ingest_errors"])
