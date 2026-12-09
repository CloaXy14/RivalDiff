"""Unit tests for HTML boilerplate removal, block extraction, and demo scenario loading."""

from pathlib import Path

from app.ingest.demo_loader import list_scenarios, load_scenario, load_scenario_snapshots
from app.ingest.extractor import extract_blocks


def test_e1_to_e5_boilerplate_order_and_signatures() -> None:
    html = """
    <html lang=" en ">
      <head>
        <meta name="description" content="Checkwise pricing" />
        <link rel="canonical" href="https://checkwise.example/pricing" />
        <script src="/assets/app.8f3a2c19.js"></script>
        <script type="application/ld+json">{"@type": "SoftwareApplication"}</script>
      </head>
      <body>
        <input type="hidden" name="csrf_token" value="a91f7c2e" />
        <header>
          <nav>
            <ul>
              <li><a href="/product">Product</a></li>
              <li><a href="/pricing">Pricing</a></li>
              <li><button>Log in</button></li>
            </ul>
          </nav>
        </header>
        <main>
          <h1>Simple pricing</h1>
          <div style="display: none">Hidden promo text</div>
          <div aria-hidden="true">Screen-reader hidden block</div>
          <div hidden>Collapsed drawer</div>
          <div id="cookie-banner" class="cookie-banner">
            <div class="cookie-banner-inner">We use cookies</div>
          </div>
          <div class="testimonial-card">Loved by agencies everywhere</div>
          <blockquote>Great product<cite>— Jane Doe</cite></blockquote>
          <blockquote>Async check-ins cut status meetings by half.</blockquote>
        </main>
        <footer>
          <p>© 2026 Checkwise SAS</p>
          <a href="/privacy">Privacy</a>
        </footer>
      </body>
    </html>
    """
    res = extract_blocks(html, "https://checkwise.example/pricing")
    assert res.lang == "en"

    # E1 signatures track meta, link, hashed script, inline JSON-LD, and CSRF input.
    e1 = res.removed_boilerplate["E1"]
    assert any(sig.startswith("script::/assets/app.8f3a2c19.js:::") for sig in e1)
    assert any(sig.startswith("script:::::") and not sig.endswith(":") for sig in e1)
    assert any(sig.startswith("input:csrf_token::a91f7c2e::") for sig in e1)
    assert any(sig.startswith("meta:description:::Checkwise pricing:") for sig in e1)

    # E2 removed footer, aria-hidden, hidden, display:none; E3 removed nested cookie banner once.
    assert "Hidden promo text" in res.removed_boilerplate["E2"]
    assert "Screen-reader hidden block" in res.removed_boilerplate["E2"]
    assert "Collapsed drawer" in res.removed_boilerplate["E2"]
    assert any("Checkwise SAS" in item for item in res.removed_boilerplate["E2"])
    assert res.removed_boilerplate["E3"] == ["We use cookies"]

    # E4 removed testimonial + attributed blockquote, kept unattributed blockquote paragraph/text.
    texts = [b.text for b in res.blocks]
    assert not any("Jane Doe" in t for t in texts)
    assert not any("Loved by agencies" in t for t in texts)
    assert res.blocks[0].kind == "nav"
    assert res.blocks[0].text == "Product · Pricing · Log in"


def test_e4_blockquote_with_br_and_accented_attribution() -> None:
    html = """
    <html><body>
      <blockquote>Amazing async workflow.<br/>– Élodie Martin</blockquote>
      <blockquote>
        <p>Quote with footer attribution should also be stripped by E4.</p>
        <footer>— Jane Doe</footer>
      </blockquote>
      <blockquote><p>Built for distributed engineering teams across Europe.</p></blockquote>
      <footer><p>© 2026 Checkwise SAS</p></footer>
    </body></html>
    """
    res = extract_blocks(html, "https://example.com/")
    texts = [b.text for b in res.blocks]
    assert not any("Élodie Martin" in t for t in texts)
    assert not any("footer attribution" in t for t in texts)
    assert not any("Checkwise SAS" in t for t in texts)
    assert any("Checkwise SAS" in item for item in res.removed_boilerplate["E2"])
    assert "Built for distributed engineering teams across Europe." in texts


def test_nav_fallback_stripped_strings() -> None:
    html = "<html><body><nav>Features | Pricing | Blog</nav></body></html>"
    res = extract_blocks(html, "https://example.com/")
    assert len(res.blocks) == 1
    assert res.blocks[0].kind == "nav"
    assert res.blocks[0].text == "Features | Pricing | Blog"


def test_cta_before_price_and_href_path_stripping() -> None:
    html = """
    <html><body>
      <div class="hero-actions">
        <a href="/signup?utm_source=google&utm_campaign=brand_a#top" class="btn btn-primary">
          Get started free
        </a>
        <button type="button">Start free</button>
        <a href="https://example.com?ref=hero" class="cta">Book a demo</a>
        <a href="#pricing" class="btn">Jump to plans</a>
        <a href="javascript:void(0)" class="btn">Open chat</a>
        <a href="/pricing" class="btn price-btn">€10 per month</a>
      </div>
    </body></html>
    """
    res = extract_blocks(html, "https://example.com/")
    by_text = {b.text: b for b in res.blocks}

    assert by_text["Get started free"].kind == "cta"
    assert by_text["Get started free"].href_path == "/signup"
    assert (
        res.cta_raw_hrefs[by_text["Get started free"].block_id]
        == "/signup?utm_source=google&utm_campaign=brand_a#top"
    )

    assert by_text["Start free"].kind == "cta"
    assert by_text["Start free"].href_path is None

    assert by_text["Book a demo"].kind == "cta"
    assert by_text["Book a demo"].href_path == "/"

    assert by_text["Jump to plans"].kind == "cta"
    assert by_text["Jump to plans"].href_path is None

    assert by_text["Open chat"].kind == "cta"
    assert by_text["Open chat"].href_path is None

    # price-btn class excludes it from CTA and classifies it as price.
    assert by_text["€10 per month"].kind == "price"


def test_price_box_container_recurses_into_children() -> None:
    html = """
    <html><body>
      <h1>Pricing</h1>
      <div class="price-box">
        <h3>Team</h3>
        <p class="price">€8 per user / month</p>
        <ul>
          <li>Unlimited users</li>
          <li>Weekly summaries</li>
        </ul>
        <a href="/signup?plan=team" class="btn">Start 14-day trial</a>
      </div>
    </body></html>
    """
    res = extract_blocks(html, "https://example.com/pricing")
    kinds = [(b.kind, b.text, b.section_path) for b in res.blocks]
    assert kinds == [
        ("heading", "Pricing", ["Pricing"]),
        ("heading", "Team", ["Pricing", "Team"]),
        ("price", "€8 per user / month", ["Pricing", "Team"]),
        ("bullet", "Unlimited users", ["Pricing", "Team"]),
        ("bullet", "Weekly summaries", ["Pricing", "Team"]),
        ("cta", "Start 14-day trial", ["Pricing", "Team"]),
    ]


def test_nested_list_table_row_and_paragraph_truncation() -> None:
    long_text = "x" * 1300
    html = f"""
    <html><body>
      <ul>
        <li>Core features
          <ul>
            <li>Slack check-ins</li>
            <li>Weekly digest</li>
          </ul>
        </li>
      </ul>
      <table>
        <tr><th>Feature</th><th>Team</th></tr>
        <tr><td>SSO (SAML)</td><td>Included</td></tr>
      </table>
      <p>{long_text}</p>
      <div class="card"><p>Nested paragraph long enough to extract.</p></div>
      <div class="leaf">Leaf div paragraph long enough to extract.</div>
    </body></html>
    """
    res = extract_blocks(html, "https://example.com/")
    assert [(b.kind, b.text) for b in res.blocks[:5]] == [
        ("bullet", "Core features"),
        ("bullet", "Slack check-ins"),
        ("bullet", "Weekly digest"),
        ("table_row", "Feature | Team"),
        ("table_row", "SSO (SAML) | Included"),
    ]
    paragraphs = [b for b in res.blocks if b.kind == "paragraph"]
    assert len(paragraphs[0].text) == 1200
    assert paragraphs[1].text == "Nested paragraph long enough to extract."
    assert paragraphs[2].text == "Leaf div paragraph long enough to extract."


def test_duplicate_collapsing_raw_texts_and_low_content() -> None:
    html = """
    <html><body>
      <h1>Pricing</h1>
      <a href="/signup" class="btn">Start free</a>
      <a href="/signup" class="btn">Start free!</a>
      <p>Pulsegrid collects async check-ins from Slack  and turns them into a
daily team pulse.</p>
      <h2>Enterprise</h2>
      <a href="/signup" class="btn">Start free</a>
    </body></html>
    """
    res = extract_blocks(html, "https://example.com/")
    # First "Start free" and "Start free!" collapse in same section; second in Enterprise stays.
    ctas = [b for b in res.blocks if b.kind == "cta"]
    assert len(ctas) == 2
    assert ctas[0].section_path == ["Pricing"]
    assert ctas[1].section_path == ["Pricing", "Enterprise"]

    para = next(b for b in res.blocks if b.kind == "paragraph")
    assert "  and turns them into a\ndaily" in res.raw_texts[para.block_id]
    assert "  " not in para.text
    assert res.low_content is True


def test_demo_loader_scenarios() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    scenarios_dir = repo_root / "demo" / "scenarios"
    if not scenarios_dir.is_dir():
        return

    metas = list_scenarios()
    assert [m.id for m in metas] == [
        "s1_pricing_overhaul",
        "s2_enterprise_pivot",
        "s3_noise_only",
    ]
    assert load_scenario("s1").id == "s1_pricing_overhaul"
    assert load_scenario("s2_enterprise_pivot").id == "s2_enterprise_pivot"

    for sid in ("s1", "s2", "s3"):
        pairs = load_scenario_snapshots(sid)
        assert pairs
        for before_res, after_res in pairs:
            assert before_res.low_content is False
            assert after_res.low_content is False
            assert before_res.total_text_chars >= 300
            assert len(before_res.blocks) >= 8
