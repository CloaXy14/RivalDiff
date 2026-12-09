"""Adversarial boundary, edge-case, redaction, and concurrency probes for RivalDiff Phase 0/1."""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any

import pytest
import structlog
from fastapi import Request
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from app.core.redaction import configure_logging, redact_str, redact_value
from app.diff.align import align_with_stats, drop_moves
from app.diff.engine import run_diff
from app.diff.materiality import (
    extract_normalized_numbers,
    score_texts,
)
from app.diff.noise import explain_noise_rules, load_noise_rules, make_comparison_key, mask_text
from app.diff.normalize import normalize
from app.ingest.demo_loader import load_scenario_snapshots
from app.ingest.extractor import Block, BlockKind, extract_blocks
from app.main import create_app


def _block(
    block_id: str,
    kind: BlockKind,
    text: str,
    key: str | None = None,
    url: str = "https://example.com/",
    section_path: list[str] | None = None,
) -> Block:
    return Block(
        block_id=block_id,
        url=url,
        section_path=section_path or [],
        kind=kind,
        text=text,
        key=(key if key is not None else make_comparison_key(text, kind=kind)),
    )


# ---------------------------------------------------------------------------
# 1. Extractor: empty/broken HTML, low_content boundaries, nesting, E4, CTAs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("raw_html", ["", "   \n\t\r  ", "<!-- comment only -->"])
def test_extractor_empty_and_whitespace_html(raw_html: str) -> None:
    res = extract_blocks(raw_html, "https://example.com/")
    assert res.blocks == []
    assert res.total_text_chars == 0
    assert res.low_content is True
    assert res.lang is None


def test_extractor_broken_html_without_body_or_closing_tags() -> None:
    broken = (
        "<div><p>First unclosed paragraph with enough length"
        "<h1>Heading One<p>Second paragraph with enough length."
    )
    res = extract_blocks(broken, "https://example.com/broken")
    assert res.low_content is True
    assert any(b.kind == "heading" and b.text == "Heading One" for b in res.blocks)
    assert any(b.kind == "paragraph" and "First unclosed paragraph" in b.text for b in res.blocks)
    assert any(b.kind == "paragraph" and "Second paragraph" in b.text for b in res.blocks)


def test_extractor_low_content_exact_boundaries() -> None:
    # 8 blocks, 299 total chars -> low_content=True (7*37 + 40 = 299).
    distinct_299 = "".join(
        [f"<p>{chr(75 + i)}{'x' * 36}</p>" for i in range(7)] + [f"<p>Z{'y' * 39}</p>"]
    )
    res_299 = extract_blocks(f"<html><body>{distinct_299}</body></html>", "https://example.com/")
    assert len(res_299.blocks) == 8
    assert res_299.total_text_chars == 299
    assert res_299.low_content is True

    # 8 blocks, 300 total chars -> low_content=False (7*37 + 41 = 300).
    distinct_300 = "".join(
        [f"<p>{chr(75 + i)}{'x' * 36}</p>" for i in range(7)] + [f"<p>Z{'y' * 40}</p>"]
    )
    res_300 = extract_blocks(f"<html><body>{distinct_300}</body></html>", "https://example.com/")
    assert len(res_300.blocks) == 8
    assert res_300.total_text_chars == 300
    assert res_300.low_content is False

    # 7 blocks, >= 300 chars -> low_content=True (7*50 = 350).
    distinct_7_blocks = "".join(f"<p>{chr(75 + i)}{'z' * 49}</p>" for i in range(7))
    res_7 = extract_blocks(f"<html><body>{distinct_7_blocks}</body></html>", "https://example.com/")
    assert len(res_7.blocks) == 7
    assert res_7.total_text_chars == 350
    assert res_7.low_content is True


def test_extractor_deeply_nested_div_and_nav() -> None:
    deep_open = "<div>" * 12
    deep_close = "</div>" * 12
    html = f"""
    <html><body>
      <header>
        <nav>
          <ul>
            <li><a href="/features">Features</a></li>
            <li><a href="/pricing">Pricing</a></li>
            <li><button type="button">Sign in</button></li>
          </ul>
        </nav>
      </header>
      {deep_open}Deeply nested leaf content that exceeds twenty chars.{deep_close}
    </body></html>
    """
    res = extract_blocks(html, "https://example.com/")
    assert [(b.kind, b.text) for b in res.blocks] == [
        ("nav", "Features · Pricing · Sign in"),
        ("paragraph", "Deeply nested leaf content that exceeds twenty chars."),
    ]


def test_extractor_blockquote_attribution_variants_and_footer_inside_blockquote() -> None:
    html = """
    <html><body>
      <blockquote><p>Unattributed product insight that should stay extracted.</p></blockquote>
      <blockquote>
        <p>Quote with accented em-dash attribution.</p>
        <cite>— Élodie Dupont</cite>
      </blockquote>
      <blockquote>
        <p>Quote with footer attribution should also be stripped by E4.</p>
        <footer>— Jane Doe</footer>
      </blockquote>
      <footer><p>© 2026 Acme Corp</p><a href="/privacy">Privacy</a></footer>
    </body></html>
    """
    res = extract_blocks(html, "https://example.com/")
    texts = [b.text for b in res.blocks]

    assert "Unattributed product insight that should stay extracted." in texts
    assert not any("accented em-dash" in t for t in texts)
    # Page footer must be stripped in E2.
    assert any("Acme Corp" in item for item in res.removed_boilerplate["E2"])
    assert not any("Acme Corp" in t for t in texts)
    # SPEC.md §5.4 E4 explicitly names <footer> inside <blockquote> as an attribution line starter;
    # the entire attributed <blockquote> must be removed by E4 rather than leaking its <p> body.
    assert not any("footer attribution" in t for t in texts)


def test_extractor_blockquote_unattributed_footer_and_blockquote_inside_page_footer() -> None:
    html = """
    <html><body>
      <blockquote>
        <p>Unattributed quote body remains when footer has no dash attribution.</p>
        <footer>Product telemetry benchmark</footer>
      </blockquote>
      <footer>
        <blockquote><p>Quote inside page footer must still be stripped by E2.</p></blockquote>
        <a href="/terms">Terms</a>
      </footer>
    </body></html>
    """
    res = extract_blocks(html, "https://example.com/")
    texts = [b.text for b in res.blocks]
    assert "Unattributed quote body remains when footer has no dash attribution." in texts
    assert not any("Quote inside page footer" in t for t in texts)
    assert any("Quote inside page footer" in item for item in res.removed_boilerplate["E2"])


def test_extractor_blockquote_double_dash_attribution_probe() -> None:
    html = """
    <html><body>
      <blockquote><p>Single dash attribution quote should be removed.</p><br/>- Alice</blockquote>
      <blockquote><p>Double dash attribution quote edge case.</p><br/>-- Bob</blockquote>
    </body></html>
    """
    res = extract_blocks(html, "https://example.com/")
    texts = [b.text for b in res.blocks]
    assert not any("Single dash attribution" in t for t in texts)
    # Spec regex is ^[—–-]\s?[A-ZÀ-ÖØ-Þ], which only matches a single dash; verify -- Bob behavior.
    assert any("Double dash attribution" in t for t in texts)


def test_extractor_cta_javascript_and_hash_hrefs() -> None:
    html = """
    <html><body>
      <a href="#pricing" class="btn">Jump to pricing</a>
      <a href="   #   " class="btn">Empty hash</a>
      <a href="javascript:void(0)" class="btn">Run script</a>
      <a href="  JAVASCRIPT:alert(1) " class="btn">Upper script</a>
      <a href="" class="btn">Blank href</a>
      <a href="https://example.com/signup?utm_source=x#hero" class="btn">Sign up now</a>
    </body></html>
    """
    res = extract_blocks(html, "https://example.com/")
    by_text = {b.text: b for b in res.blocks}
    for label in ("Jump to pricing", "Empty hash", "Run script", "Upper script", "Blank href"):
        assert by_text[label].kind == "cta"
        assert by_text[label].href_path is None
        assert by_text[label].block_id not in res.cta_raw_hrefs

    assert by_text["Sign up now"].href_path == "/signup"
    assert res.cta_raw_hrefs[by_text["Sign up now"].block_id] == (
        "https://example.com/signup?utm_source=x#hero"
    )


# ---------------------------------------------------------------------------
# 2. Unicode normalization idempotency
# ---------------------------------------------------------------------------


_TRICKY_UNICODE_CHARS = st.sampled_from(
    [
        "a",
        "e",
        "é",
        "３",
        "０",
        "，",
        "．",
        "\u0301",  # combining acute accent
        "\u0308",  # combining diaeresis
        "\u200b",  # zero-width space
        "\u200c",  # ZWNJ
        "\u200d",  # ZWJ
        "\ufeff",  # BOM
        "\u200e",  # LRM
        "\u200f",  # RLM
        "\u202e",  # RLO
        "\u2067",  # RLI
        "\u00a0",  # NBSP
        "\u2014",  # em-dash
        "\u2019",  # right single quote
        " ",
        "\n",
    ]
)


@given(st.text(alphabet=_TRICKY_UNICODE_CHARS, max_size=60))
def test_normalize_idempotent_on_adversarial_unicode(value: str) -> None:
    once = normalize(value)
    twice = normalize(once)
    assert once == twice


def test_normalize_and_numbers_with_fullwidth_rtl_and_zwj() -> None:
    assert normalize("€３，０００\u200d per\u200b year") == "€3,000 per year"
    assert normalize("Cafe\u200b\u0301\u200f") == "Café\u200f"
    assert normalize(normalize("Cafe\u200b\u0301\u200f")) == "Café\u200f"
    assert extract_normalized_numbers("€３，０００") == {Decimal("3000"): 1}
    assert make_comparison_key("“３０００”!", kind="heading") == "3000"


# ---------------------------------------------------------------------------
# 3. Number normalization & materiality edge cases
# ---------------------------------------------------------------------------


def test_number_normalization_equivalences_and_dates() -> None:
    assert extract_normalized_numbers("1,000.50") == {Decimal("1000.5"): 1}
    assert extract_normalized_numbers("1 000,50") == {Decimal("1000.5"): 1}
    assert extract_normalized_numbers("€2,000") == {Decimal("2000"): 1}
    assert extract_normalized_numbers("€2000") == {Decimal("2000"): 1}
    assert extract_normalized_numbers("0") == {Decimal("0"): 1}
    assert extract_normalized_numbers("0.0") == {Decimal("0"): 1}

    # Dates must be masked before number extraction so date edits never trigger numeric_delta.
    date_res = score_texts("paragraph", "modified", "2026-11-30", "2026-12-07", similarity=0.6)
    assert date_res.numeric_delta is False
    assert extract_normalized_numbers("2026-11-30") == {}
    assert extract_normalized_numbers("2026-12-07") == {}


def test_materiality_small_edit_cutoff_and_clamping() -> None:
    # m < 0.08 with delta_num=0 and delta_kw=0 -> non-material.
    no_delta = score_texts(
        "price",
        "modified",
        "Custom pricing plan",
        "Custom pricing plans",
        similarity=0.95,
    )
    assert no_delta.numeric_delta is False
    assert no_delta.keyword_delta is False
    assert no_delta.material is False

    # m < 0.08 with delta_num=1 -> overrides small-edit cutoff and reaches >= 0.45.
    with_num = score_texts(
        "price",
        "modified",
        "€10 per user / month",
        "€12 per user / month",
        similarity=0.95,
    )
    assert with_num.numeric_delta is True
    assert with_num.keyword_delta is False
    assert with_num.score == 0.65
    assert with_num.material is True

    # Score clamping at 2.0 (including extreme negative similarity input).
    maxed = score_texts("price", "added", "", "€99 enterprise", similarity=0.0)
    assert maxed.score == 2.0
    assert maxed.material is True

    over_max = score_texts(
        "price",
        "modified",
        "Starter",
        "€99 enterprise",
        similarity=-0.5,
    )
    assert over_max.score == 2.0


def test_noise_masking_and_explanation_edges() -> None:
    rules = load_noise_rules()
    assert explain_noise_rules(
        "Updated 2026-11-30",
        "Updated 2026-12-07",
        kind="paragraph",
        rules=rules,
    ) == ["N07"]
    assert mask_text("€2,000 per year", kind="price", rules=rules) == ("€2,000 per year", [])


# ---------------------------------------------------------------------------
# 4. Alignment tie-breaking & drop_moves with duplicates
# ---------------------------------------------------------------------------


def test_align_tie_breaking_deterministic_on_equal_similarity() -> None:
    # Construct two left and two right blocks of the same kind with identical pairwise similarities.
    before = [
        _block("b1", "bullet", "Alpha plan one", key="alpha plan one"),
        _block("b0", "bullet", "Alpha plan two", key="alpha plan two"),
    ]
    after = [
        _block("a1", "bullet", "Alpha plan six", key="alpha plan six"),
        _block("a0", "bullet", "Alpha plan ten", key="alpha plan ten"),
    ]
    changes, reorder_count, _ = align_with_stats(before, after)
    assert reorder_count == 0
    # Tie-breaker (-sim, l.block_id, r.block_id) pairs deterministically.
    modified_pairs = [
        (c.before.block_id, c.after.block_id)  # type: ignore[union-attr]
        for c in changes
        if c.op == "modified"
    ]
    assert len(modified_pairs) == 2

    # Explicitly force identical similarity between b0/b1 and a0/a1:
    before_exact = [
        _block("b1", "heading", "Tier A", key="tier ax"),
        _block("b0", "heading", "Tier B", key="tier bx"),
    ]
    after_exact = [
        _block("a1", "heading", "Tier C", key="tier cx"),
        _block("a0", "heading", "Tier D", key="tier dx"),
    ]
    changes_exact, _, _ = align_with_stats(before_exact, after_exact)
    pairs_exact = sorted(
        (c.before.block_id, c.after.block_id)  # type: ignore[union-attr]
        for c in changes_exact
        if c.op == "modified"
    )
    assert pairs_exact == [("b0", "a0"), ("b1", "a1")]


def test_drop_moves_handles_duplicate_keys_one_to_one() -> None:
    b0 = _block("b0", "bullet", "SSO included", key="sso included", section_path=["Pro"])
    b1 = _block("b1", "bullet", "SSO included", key="sso included", section_path=["Scale"])
    a0 = _block("a0", "bullet", "SSO included", key="sso included", section_path=["Enterprise"])

    from app.diff.align import RawChange

    raw = [
        RawChange(op="removed", before=b0),
        RawChange(op="removed", before=b1),
        RawChange(op="added", after=a0),
    ]
    remaining, reorder_count = drop_moves(raw)
    assert reorder_count == 1
    assert len(remaining) == 1
    assert remaining[0].op == "removed"
    assert remaining[0].before is not None
    assert remaining[0].before.block_id == "b1"


# ---------------------------------------------------------------------------
# 5. Redaction & BYOK header stripping edge cases
# ---------------------------------------------------------------------------


def test_redaction_nested_containers_multiple_keys_and_case_insensitive_keys() -> None:
    k_groq = "gsk_" + "alpha123"
    k_gemini = "AIza" + "beta456"
    k_or = "sk-or-v1-" + "gamma789"
    k_bearer = "tok_" + "delta000"

    multi = f"first={k_groq} second={k_gemini} third={k_or} fourth=Bearer {k_bearer}"
    redacted_multi = redact_str(multi)
    for secret in (k_groq, k_gemini, k_or, k_bearer):
        assert secret not in redacted_multi

    nested: dict[str, Any] = {
        "API_KEY": "raw-" + "key-1",
        "  X-RivalDiff-BYOK-Key  ": k_groq,
        "items": [
            (
                {"Token": "secret-" + "tok", "ok": f"leak {k_gemini}"},
                [f"Bearer {k_bearer}", {"SeCrEt": "hidden-" + "val"}],
            )
        ],
    }
    cleaned = redact_value(nested)
    dumped = json.dumps(cleaned)
    all_secrets = (
        k_groq,
        k_gemini,
        k_or,
        k_bearer,
        "raw-" + "key-1",
        "secret-" + "tok",
        "hidden-" + "val",
    )
    for secret in all_secrets:
        assert secret not in dumped
    assert cleaned["API_KEY"] == "[REDACTED]"
    assert cleaned["  X-RivalDiff-BYOK-Key  "] == "[REDACTED]"


def test_byok_header_stripping_mixed_case_and_multiple_headers(
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret_a = "gsk_" + "first999"
    secret_b = "gsk_" + "second888"
    test_app = create_app()
    captured_scope: dict[str, Any] = {}

    @test_app.get("/_test/byok-multi")
    async def inspect(request: Request) -> dict[str, str]:
        captured_scope["headers"] = [(k.lower(), v) for k, v in request.scope["headers"]]
        captured_scope["state"] = request.state.byok_key
        configure_logging()
        structlog.get_logger("byok_probe").info("probe", headers=dict(request.headers))
        return {"ok": "true"}

    client = TestClient(test_app)
    resp = client.get(
        "/_test/byok-multi",
        headers=[
            ("x-rivaldiff-byok-key", secret_a),
            ("X-RIVALDIFF-BYOK-KEY", secret_b),
            ("X-Safe-Header", "visible"),
        ],
    )
    assert resp.status_code == 200
    header_names = [name for name, _ in captured_scope["headers"]]
    assert b"x-rivaldiff-byok-key" not in header_names
    assert captured_scope["state"] == secret_b
    out = capsys.readouterr()
    assert secret_a not in (out.out + out.err)
    assert secret_b not in (out.out + out.err)


# ---------------------------------------------------------------------------
# 6. Multi-threaded determinism across concurrent run_diff calls
# ---------------------------------------------------------------------------


def test_concurrent_run_diff_determinism() -> None:
    baseline_pairs = load_scenario_snapshots("s1")
    expected_json = json.dumps(
        run_diff(baseline_pairs).model_dump(mode="json"),
        indent=2,
        sort_keys=True,
    )
    expected_sha = hashlib.sha256(expected_json.encode("utf-8")).hexdigest()

    def _worker(idx: int) -> str:
        # Interleave S1, S2, S3 snapshot loading & diffing concurrently in the same process.
        _ = idx
        s2_pairs = load_scenario_snapshots("s2")
        _ = run_diff(s2_pairs)
        s1_pairs = load_scenario_snapshots("s1")
        payload = json.dumps(
            run_diff(s1_pairs).model_dump(mode="json"),
            indent=2,
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    with ThreadPoolExecutor(max_workers=8) as pool:
        digests = list(pool.map(_worker, range(24)))

    assert all(digest == expected_sha for digest in digests)
