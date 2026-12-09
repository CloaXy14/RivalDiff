"""Unit tests for deterministic noise-masking rules N01-N09 and rule explanation."""

from pathlib import Path

from app.diff.noise import (
    DEFAULT_NOISE_RULES_PATH,
    NoiseRule,
    explain_noise_rules,
    is_droppable_key,
    load_noise_rules,
    make_comparison_key,
    mask_text,
)


def _rules() -> list[NoiseRule]:
    if DEFAULT_NOISE_RULES_PATH.is_file():
        return load_noise_rules()
    return [
        NoiseRule(
            id="N07",
            name="last_updated",
            replacement="<UPDATED>",
            patterns=[r"^(?:last\s+(?:updated|deployed|modified)|updated|mis\s+[àa]\s+jour)\b.*$"],
        ),
        NoiseRule(
            id="N01",
            name="copyright",
            replacement="©YEAR",
            patterns=[
                r"©\s?(?:\d{4}\s?-\s?)?\d{4}",
                r"\bcopyright\s(?:\d{4}\s?-\s?)?\d{4}",
            ],
        ),
        NoiseRule(
            id="N02",
            name="abs_dates",
            replacement="<DATE>",
            patterns=[
                r"\b\d{4}-\d{2}-\d{2}(?:T[\d:.]+Z?)?\b",
                r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2},?\s+\d{4}\b",
                r"\b\d{1,2}\s+(?:janvier|février|fevrier|mars|avril|mai|juin|juillet|août|aout|septembre|octobre|novembre|décembre|decembre)\s+\d{4}\b",
            ],
        ),
        NoiseRule(
            id="N03",
            name="relative_time",
            replacement="<RELTIME>",
            patterns=[
                r"\b\d+\s+(?:seconds?|minutes?|mins?|hours?|days?|weeks?)\s+ago\b",
                r"\bil y a \d+\s+\w+",
                r"\b(?:just now|yesterday|today)\b",
            ],
        ),
        NoiseRule(
            id="N04",
            name="clock_times",
            replacement="<TIME>",
            patterns=[r"\b\d{1,2}:\d{2}(?::\d{2})?\s?(?:am|pm|utc|cet|cest|gmt)?\b"],
        ),
        NoiseRule(
            id="N05",
            name="ids_and_hashes",
            replacement="<ID>",
            patterns=[
                r"\b[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\b",
                r"\b[0-9a-f]{16,}\b",
            ],
        ),
        NoiseRule(
            id="N06",
            name="live_counters",
            replacement="<LIVECOUNT>",
            patterns=[
                r"\b\d+(?:[.,\s]\d{3})*\s+(?:people|users|teams)\s+(?:online|viewing|right now)\b"
            ],
        ),
        NoiseRule(
            id="N09",
            name="tracking_params",
            replacement="",
            patterns=[r"[?&](?:utm_[a-z0-9_]+|ref|gclid|fbclid|sessionid|sid)=[^&\s]+"],
        ),
    ]


def test_load_noise_rules_from_config(tmp_path: Path) -> None:
    rules = _rules()
    assert [rule.id for rule in rules] == ["N07", "N01", "N02", "N03", "N04", "N05", "N06", "N09"]

    custom = tmp_path / "rules.yaml"
    custom.write_text(
        "rules:\n"
        "  - id: N01\n"
        "    name: copyright\n"
        "    replacement: '©YEAR'\n"
        "    patterns:\n"
        "      - '©\\s?\\d{4}'\n",
        encoding="utf-8",
    )
    loaded_custom = load_noise_rules(custom)
    assert len(loaded_custom) == 1
    assert loaded_custom[0].id == "N01"


def test_masks_n01_copyright() -> None:
    rules = _rules()
    masked, triggered = mask_text("© 2025 - 2026 Checkwise SAS", rules=rules)
    assert masked == "©YEAR Checkwise SAS"
    assert triggered == ["N01"]

    masked2, triggered2 = mask_text("Copyright 2026 Pulsegrid Ltd", rules=rules)
    assert masked2 == "©YEAR Pulsegrid Ltd"
    assert triggered2 == ["N01"]


def test_masks_n02_dates() -> None:
    rules = _rules()
    assert mask_text("Released 2026-12-07T09:00:00Z", rules=rules) == ("Released <DATE>", ["N02"])
    assert mask_text("Released Nov 30, 2026.", rules=rules) == ("Released <DATE>.", ["N02"])
    assert mask_text("Publié le 7 décembre 2026", rules=rules) == ("Publié le <DATE>", ["N02"])


def test_masks_n03_relative_time() -> None:
    rules = _rules()
    assert mask_text("Synced 14 minutes ago", rules=rules) == ("Synced <RELTIME>", ["N03"])
    assert mask_text("Synchronisé il y a 5 minutes", rules=rules) == (
        "Synchronisé <RELTIME>",
        ["N03"],
    )
    assert mask_text("Seen yesterday", rules=rules) == ("Seen <RELTIME>", ["N03"])


def test_masks_n04_clock_times() -> None:
    rules = _rules()
    masked, triggered = mask_text(
        "Status: All systems operational · Updated 09:42 UTC",
        rules=rules,
    )
    assert masked == "Status: All systems operational · Updated <TIME>"
    assert triggered == ["N04"]


def test_masks_n05_ids_and_hashes() -> None:
    rules = _rules()
    uuid = "123e4567-e89b-12d3-a456-426614174000"
    assert mask_text(f"Build {uuid}", rules=rules) == ("Build <ID>", ["N05"])
    assert mask_text("Commit a1b2c3d4e5f60718293a", rules=rules) == ("Commit <ID>", ["N05"])


def test_masks_n06_live_counters() -> None:
    rules = _rules()
    masked, triggered = mask_text("1,240 people viewing right now", rules=rules)
    assert masked == "<LIVECOUNT> right now"
    assert triggered == ["N06"]


def test_masks_n07_last_updated() -> None:
    rules = _rules()
    assert mask_text("Last deployed 14 minutes ago", rules=rules) == ("<UPDATED>", ["N07"])
    assert mask_text("Mis à jour le 7 décembre 2026", rules=rules) == ("<UPDATED>", ["N07"])


def test_masks_n08_punctuation() -> None:
    rules = _rules()
    masked_h, trig_h = mask_text("“Standups that don’t interrupt”!", kind="heading", rules=rules)
    assert masked_h == "Standups that don't interrupt"
    assert trig_h == ["N08"]

    masked_cta, trig_cta = mask_text("Start free…", kind="cta", rules=rules)
    assert masked_cta == "Start free"
    assert trig_cta == ["N08"]

    masked_para, trig_para = mask_text("Start free.", kind="paragraph", rules=rules)
    assert masked_para == "Start free."
    assert trig_para == []


def test_masks_n09_tracking_params() -> None:
    rules = _rules()
    masked, triggered = mask_text(
        "Visit /signup?utm_source=google&utm_campaign=brand_a&gclid=123",
        rules=rules,
    )
    assert masked == "Visit /signup"
    assert triggered == ["N09"]


def test_masks_preserves_price_2000() -> None:
    rules = _rules()
    for kind in (None, "price", "paragraph", "heading", "cta"):
        masked, triggered = mask_text("€2,000 per year", kind=kind, rules=rules)
        assert masked == "€2,000 per year"
        assert triggered == []


def test_droppable_keys() -> None:
    assert is_droppable_key("") is True
    assert is_droppable_key("ab") is True
    assert is_droppable_key("...") is True
    assert is_droppable_key("---") is True
    assert is_droppable_key("€0") is True
    assert is_droppable_key("€0 / month") is False
    assert is_droppable_key("faq") is False


def test_explain_noise_rules() -> None:
    rules = _rules()
    assert explain_noise_rules(
        "© 2025 Checkwise SAS",
        "© 2026 Checkwise SAS",
        kind="paragraph",
        rules=rules,
    ) == ["N01"]
    assert explain_noise_rules(
        "Status: All systems operational · Updated 09:42 UTC",
        "Status: All systems operational · Updated 17:15 UTC",
        kind="paragraph",
        rules=rules,
    ) == ["N04"]
    assert explain_noise_rules(
        "Last deployed 14 minutes ago",
        "Last deployed 2 hours ago",
        kind="paragraph",
        rules=rules,
    ) == ["N07"]
    assert explain_noise_rules(
        '"Standups that don\'t interrupt"',
        "Standups that don't interrupt!",
        kind="heading",
        rules=rules,
    ) == ["N08"]
    assert explain_noise_rules(
        "Start free...",
        "Start free",
        kind="cta",
        rules=rules,
    ) == ["N08"]
    assert explain_noise_rules(
        "WEEKLY DIGEST",
        "Weekly digest",
        kind="paragraph",
        rules=rules,
    ) == ["normalize"]
    assert make_comparison_key(
        "“Standups that don’t interrupt”!", kind="heading", rules=rules
    ) == make_comparison_key("Standups that don't interrupt", kind="heading", rules=rules)
