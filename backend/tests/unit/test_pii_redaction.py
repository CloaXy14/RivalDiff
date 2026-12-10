"""Unit tests for deterministic PII redaction (emails, phones, @handles, extraction scrubbing)."""

from __future__ import annotations

from app.ingest.extractor import extract_blocks
from app.ingest.pii import (
    REDACTED_EMAIL,
    REDACTED_HANDLE,
    REDACTED_PHONE,
    scrub_extraction_result,
    scrub_text,
)


def test_scrub_text_redacts_emails_and_preserves_asset_density_filenames() -> None:
    raw = (
        "Email sales+eu@acme.co.uk or support@example.org. "
        "Images: hero@2x.png and badge@3x.webp stay untouched."
    )
    res = scrub_text(raw)

    assert "sales+eu@acme.co.uk" not in res.text
    assert "support@example.org" not in res.text
    assert res.text.count(REDACTED_EMAIL) == 2
    assert "hero@2x.png" in res.text
    assert "badge@3x.webp" in res.text
    assert res.emails == 2
    assert res.phones == 0
    assert res.handles == 0
    assert res.total == 2


def test_scrub_text_redacts_international_french_us_phones_without_false_positives() -> None:
    raw = (
        "Call FR 06 12 34 56 78, FR alt 01.23.45.67.89, "
        "E.164 +33 1 23 45 67 89, US (415) 555-0199 or 415-555-0188, local 555-0199. "
        "Prices: €49 / month, $1,200.00 / year, 1,000,000 events, year 2026, "
        "range 10-50 seats, 100-5000 users, released 2026-12-08, v2.5.0."
    )
    res = scrub_text(raw)

    for sensitive in (
        "06 12 34 56 78",
        "01.23.45.67.89",
        "+33 1 23 45 67 89",
        "(415) 555-0199",
        "415-555-0188",
        "555-0199",
    ):
        assert sensitive not in res.text

    assert res.phones == 6
    assert "€49" in res.text
    assert "$1,200.00" in res.text
    assert "1,000,000" in res.text
    assert "2026" in res.text
    assert "10-50 seats" in res.text
    assert "100-5000 users" in res.text
    assert "2026-12-08" in res.text
    assert "v2.5.0" in res.text


def test_scrub_text_redacts_handles_and_skips_css_at_rules_and_density_suffixes() -> None:
    raw = (
        "Follow @acme_founder and (@jane.doe) or ping @team_lead. "
        "Ignore @media (min-width: 768px), @import, @keyframes, @font-face, "
        "@layer, @supports, @page, @charset, @tailwind, @apply, and @2x / @3x."
    )
    res = scrub_text(raw)

    assert "@acme_founder" not in res.text
    assert "@jane.doe" not in res.text
    assert "@team_lead" not in res.text
    assert res.text.count(REDACTED_HANDLE) == 3
    assert res.handles == 3

    for preserved in (
        "@media",
        "@import",
        "@keyframes",
        "@font-face",
        "@layer",
        "@supports",
        "@page",
        "@charset",
        "@tailwind",
        "@apply",
        "@2x",
        "@3x",
    ):
        assert preserved in res.text


def test_scrub_extraction_result_cleans_all_fields_and_recomputes_keys() -> None:
    html = """
    <html lang="en">
      <body>
        <main>
          <h2>Contact @founder_ops</h2>
          <p>
            Reach out to sales@competitor.example or call +33 6 12 34 56 78 for enterprise pricing.
          </p>
          <a class="btn" href="mailto:hello@competitor.example">Email sales</a>
          <a class="cta" href="tel:+14155550199">Call sales</a>
          <div class="testimonial">Loved it! — Alice Smith, VP Ops</div>
          <div class="cookie-banner">Cookie help: privacy@competitor.example</div>
          <footer>Copyright 2026 — Call 01 23 45 67 89</footer>
        </main>
      </body>
    </html>
    """
    ext = extract_blocks(html, "https://competitor.example/pricing")
    scrubbed, counts = scrub_extraction_result(ext)

    serialized = scrubbed.model_dump_json()
    for pii in (
        "@founder_ops",
        "sales@competitor.example",
        "+33 6 12 34 56 78",
        "hello@competitor.example",
        "+14155550199",
        "privacy@competitor.example",
        "01 23 45 67 89",
        "Alice Smith",
    ):
        assert pii not in serialized

    assert counts["emails"] >= 3
    assert counts["phones"] >= 3
    assert counts["handles"] >= 1
    assert counts["total"] == counts["emails"] + counts["phones"] + counts["handles"]

    # section_path and block.key must reflect scrubbed text
    para = next(b for b in scrubbed.blocks if b.kind == "paragraph")
    assert para.section_path == [f"Contact {REDACTED_HANDLE}"]
    assert REDACTED_EMAIL in para.text
    assert REDACTED_PHONE in para.text
    assert "[redacted_email]" in para.key
    assert "[redacted_phone]" in para.key

    # CTA href_path and cta_raw_hrefs must be scrubbed
    email_cta = next(b for b in scrubbed.blocks if b.kind == "cta" and b.text == "Email sales")
    assert email_cta.href_path == REDACTED_EMAIL
    assert scrubbed.cta_raw_hrefs[email_cta.block_id] == f"mailto:{REDACTED_EMAIL}"

    tel_cta = next(b for b in scrubbed.blocks if b.kind == "cta" and b.text == "Call sales")
    assert tel_cta.href_path == REDACTED_PHONE
    assert scrubbed.cta_raw_hrefs[tel_cta.block_id] == f"tel:{REDACTED_PHONE}"

    # Removed boilerplate strings (E2/E3) must also be scrubbed
    assert any(REDACTED_PHONE in item for item in scrubbed.removed_boilerplate.get("E2", []))
    assert any(REDACTED_EMAIL in item for item in scrubbed.removed_boilerplate.get("E3", []))
