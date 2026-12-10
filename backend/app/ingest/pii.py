"""Deterministic PII redaction for extracted snapshots prior to persistence and LLM calls."""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass

from app.diff.noise import make_comparison_key
from app.ingest.extractor import Block, ExtractionResult

REDACTED_EMAIL = "[REDACTED_EMAIL]"
REDACTED_PHONE = "[REDACTED_PHONE]"
REDACTED_HANDLE = "[REDACTED_HANDLE]"

_ASSET_DENSITY_DOMAIN_RE = re.compile(
    r"^[1-4]x\.(?:png|jpe?g|webp|gif|svg|avif|ico)$",
    re.IGNORECASE,
)

_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})(?![A-Za-z0-9_-])"
)

_PHONE_CANDIDATE_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?:"
    # International E.164 or formatted with leading +
    r"\+[1-9]\d{0,2}(?:[\s.\-]?\(?\d{1,4}\)?){1,5}"
    r"|"
    # Parenthesized area code (with optional country code)
    r"(?:\+?\d{1,3}[\s.\-]?)?\(\d{2,4}\)[\s.\-]?\d{2,4}(?:[\s.\-]?\d{2,4}){1,2}"
    r"|"
    # French domestic 10-digit (grouped 0X XX XX XX XX or ungrouped 0Xxxxxxxxx)
    r"0[1-9](?:[\s.\-]\d{2}){4}"
    r"|"
    r"0[1-9]\d{8}"
    r"|"
    # US/international separated groups (>= 7 digits)
    r"(?:\+?1[\s.\-])?\d{3}[\s.\-]\d{3}[\s.\-]\d{4}"
    r"|"
    r"\d{3}[\s.\-]\d{4}"
    r")"
    r"(?![A-Za-z0-9])"
)

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_IPV4_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_COMMA_NUMBER_RE = re.compile(r"^\d{1,3}(?:,\d{3})+$")
_SPACE_THOUSANDS_RE = re.compile(r"^\d{1,3}(?:\s\d{3})+$")
_SIMPLE_RANGE_RE = re.compile(r"^(\d{3})-(\d{4})$")

_CURRENCY_PREFIX_RE = re.compile(r"[€$£¥]\s*$")
_CURRENCY_OR_UNIT_SUFFIX_RE = re.compile(
    r"^\s*(?:€|EUR|USD|GBP|%|users?|seats?|employees?|members?|teams?|items?|px|ms)\b",
    re.IGNORECASE,
)

_CSS_AT_RULES: frozenset[str] = frozenset(
    {
        "media",
        "import",
        "keyframes",
        "-webkit-keyframes",
        "-moz-keyframes",
        "font-face",
        "layer",
        "supports",
        "page",
        "charset",
        "tailwind",
        "apply",
        "namespace",
        "property",
        "container",
        "scope",
        "starting-style",
        "document",
        "viewport",
        "counter-style",
        "font-palette-values",
    }
)
_DENSITY_SUFFIX_RE = re.compile(r"^[1-4]x$", re.IGNORECASE)

_HANDLE_RE = re.compile(
    r"(?:^|(?<=[\s(\[{\"'/:,;]))@([A-Za-z0-9_](?:[A-Za-z0-9_.-]*[A-Za-z0-9_])?)"
)

_TEL_HREF_RE = re.compile(r"^(tel:)(\+?[0-9][0-9\s.\-()]{5,})$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class PiiRedactionResult:
    """Result of scrubbing emails, phone numbers, and social handles from a string."""

    text: str
    emails: int
    phones: int
    handles: int

    @property
    def total(self) -> int:
        return self.emails + self.phones + self.handles

    @property
    def counts_dict(self) -> dict[str, int]:
        return {
            "emails": self.emails,
            "phones": self.phones,
            "handles": self.handles,
            "total": self.total,
        }


def _is_valid_phone_match(full_text: str, start: int, end: int, match_str: str) -> bool:
    digits = [ch for ch in match_str if ch.isdigit()]
    if not (7 <= len(digits) <= 15):
        return False

    if _ISO_DATE_RE.match(match_str):
        return False
    if _IPV4_RE.match(match_str):
        return False
    if _VERSION_RE.match(match_str):
        return False
    if _COMMA_NUMBER_RE.match(match_str) or _SPACE_THOUSANDS_RE.match(match_str):
        return False

    # Avoid currency amounts or unit quantities (e.g. "€100-5000", "100-5000 users")
    prefix = full_text[max(0, start - 4) : start]
    suffix = full_text[end : min(len(full_text), end + 20)]
    if _CURRENCY_PREFIX_RE.search(prefix):
        return False
    if _CURRENCY_OR_UNIT_SUFFIX_RE.match(suffix):
        return False

    # Avoid plain 3-4 digit numeric ranges like "100-2000" or "500-1000"
    range_match = _SIMPLE_RANGE_RE.match(match_str)
    if range_match is not None:
        left_val = int(range_match.group(1))
        right_str = range_match.group(2)
        right_val = int(right_str)
        # In US 7-digit phone numbers (e.g. 555-0199), right side often starts with 0
        # or isn't a round hundred/thousand range above left_val.
        if not right_str.startswith("0") and left_val < right_val and right_val % 100 == 0:
            return False

    return True


def scrub_text(text: str) -> PiiRedactionResult:
    """Redact emails, phone numbers, and @handles from text in deterministic order."""
    if not text:
        return PiiRedactionResult(text=text, emails=0, phones=0, handles=0)

    email_count = 0

    def _replace_email(match: re.Match[str]) -> str:
        nonlocal email_count
        matched = match.group(1)
        domain = matched.split("@", 1)[1]
        if _ASSET_DENSITY_DOMAIN_RE.match(domain):
            return matched
        email_count += 1
        return REDACTED_EMAIL

    after_emails = _EMAIL_RE.sub(_replace_email, text)

    phone_count = 0

    def _replace_phone(match: re.Match[str]) -> str:
        nonlocal phone_count
        candidate = match.group(0)
        if not _is_valid_phone_match(after_emails, match.start(), match.end(), candidate):
            return candidate
        phone_count += 1
        return REDACTED_PHONE

    after_phones = _PHONE_CANDIDATE_RE.sub(_replace_phone, after_emails)

    handle_count = 0

    def _replace_handle(match: re.Match[str]) -> str:
        nonlocal handle_count
        handle_body = match.group(1)
        lowered = handle_body.casefold()
        if (
            lowered in _CSS_AT_RULES
            or _DENSITY_SUFFIX_RE.match(handle_body)
            or _ASSET_DENSITY_DOMAIN_RE.match(handle_body)
        ):
            return match.group(0)
        handle_count += 1
        return REDACTED_HANDLE

    after_handles = _HANDLE_RE.sub(_replace_handle, after_phones)

    return PiiRedactionResult(
        text=after_handles,
        emails=email_count,
        phones=phone_count,
        handles=handle_count,
    )


def scrub_href_value(value: str) -> PiiRedactionResult:
    """Scrub PII from href_path or raw href strings, including percent-encoded mailto:/tel:."""
    res = scrub_text(value)
    if "%" in value:
        decoded = urllib.parse.unquote(value)
        if decoded != value:
            decoded_res = scrub_text(decoded)
            if decoded_res.total > res.total:
                res = decoded_res
            elif res.phones == 0 and decoded_res.phones == 0:
                tel_decoded = _TEL_HREF_RE.match(decoded.strip())
                if tel_decoded is not None:
                    return PiiRedactionResult(
                        text=f"{tel_decoded.group(1)}{REDACTED_PHONE}",
                        emails=decoded_res.emails,
                        phones=1,
                        handles=decoded_res.handles,
                    )
    if res.phones == 0:
        tel_match = _TEL_HREF_RE.match(res.text.strip())
        if tel_match is not None:
            return PiiRedactionResult(
                text=f"{tel_match.group(1)}{REDACTED_PHONE}",
                emails=res.emails,
                phones=1,
                handles=res.handles,
            )
    return res


_scrub_href_value = scrub_href_value


def scrub_extraction_result(ext: ExtractionResult) -> tuple[ExtractionResult, dict[str, int]]:
    """Scrub PII from an ExtractionResult after extract_blocks() and recompute block keys."""
    emails = 0
    phones = 0
    handles = 0

    counted_headings: set[str] = set()
    scrubbed_blocks: list[Block] = []
    scrubbed_raw_texts: dict[str, str] = {}
    scrubbed_cta_raw_hrefs: dict[str, str] = {}

    for block in ext.blocks:
        text_res = scrub_text(block.text)
        emails += text_res.emails
        phones += text_res.phones
        handles += text_res.handles
        if block.kind == "heading":
            counted_headings.add(block.text)

        new_section_path: list[str] = []
        for heading in block.section_path:
            h_res = scrub_text(heading)
            new_section_path.append(h_res.text)
            if heading not in counted_headings:
                counted_headings.add(heading)
                emails += h_res.emails
                phones += h_res.phones
                handles += h_res.handles

        new_href_path: str | None = block.href_path
        href_emails = 0
        href_phones = 0
        href_handles = 0
        raw_href = ext.cta_raw_hrefs.get(block.block_id)
        if block.href_path is not None:
            href_res = _scrub_href_value(block.href_path)
            if (
                href_res.phones == 0
                and raw_href is not None
                and raw_href.lower().startswith("tel:")
                and sum(ch.isdigit() for ch in urllib.parse.unquote(block.href_path)) >= 5
            ):
                href_res = PiiRedactionResult(
                    text=REDACTED_PHONE,
                    emails=href_res.emails,
                    phones=1,
                    handles=href_res.handles,
                )
            new_href_path = href_res.text
            href_emails = href_res.emails
            href_phones = href_res.phones
            href_handles = href_res.handles
            emails += href_emails
            phones += href_phones
            handles += href_handles

        if raw_href is not None:
            raw_href_res = _scrub_href_value(raw_href)
            scrubbed_cta_raw_hrefs[block.block_id] = raw_href_res.text
            emails += max(0, raw_href_res.emails - href_emails)
            phones += max(0, raw_href_res.phones - href_phones)
            handles += max(0, raw_href_res.handles - href_handles)

        raw_text = ext.raw_texts.get(block.block_id)
        if raw_text is not None:
            raw_res = scrub_text(raw_text)
            scrubbed_raw_texts[block.block_id] = raw_res.text
            emails += max(0, raw_res.emails - text_res.emails)
            phones += max(0, raw_res.phones - text_res.phones)
            handles += max(0, raw_res.handles - text_res.handles)

        new_key = make_comparison_key(text_res.text, kind=block.kind)
        scrubbed_blocks.append(
            Block(
                block_id=block.block_id,
                url=block.url,
                section_path=new_section_path,
                kind=block.kind,
                text=text_res.text,
                key=new_key,
                href_path=new_href_path,
            )
        )

    # Scrub any remaining cta_raw_hrefs or raw_texts keys not attached to ext.blocks
    seen_block_ids = {b.block_id for b in ext.blocks}
    for bid, raw_href in ext.cta_raw_hrefs.items():
        if bid not in seen_block_ids:
            r_res = _scrub_href_value(raw_href)
            scrubbed_cta_raw_hrefs[bid] = r_res.text
            emails += r_res.emails
            phones += r_res.phones
            handles += r_res.handles
    for bid, raw_text in ext.raw_texts.items():
        if bid not in seen_block_ids:
            r_res = scrub_text(raw_text)
            scrubbed_raw_texts[bid] = r_res.text
            emails += r_res.emails
            phones += r_res.phones
            handles += r_res.handles

    scrubbed_boilerplate: dict[str, list[str]] = {}
    for rule_id, items in ext.removed_boilerplate.items():
        scrubbed_items: list[str] = []
        for item in items:
            b_res = scrub_text(item)
            scrubbed_items.append(b_res.text)
            emails += b_res.emails
            phones += b_res.phones
            handles += b_res.handles
        scrubbed_boilerplate[rule_id] = scrubbed_items

    total_text_chars = sum(len(block.text) for block in scrubbed_blocks)
    low_content = ext.low_content or total_text_chars < 300 or len(scrubbed_blocks) < 8

    scrubbed_ext = ExtractionResult(
        url=ext.url,
        blocks=scrubbed_blocks,
        low_content=low_content,
        total_text_chars=total_text_chars,
        lang=ext.lang,
        removed_boilerplate=scrubbed_boilerplate,
        raw_texts=scrubbed_raw_texts,
        cta_raw_hrefs=scrubbed_cta_raw_hrefs,
    )
    counts = {
        "emails": emails,
        "phones": phones,
        "handles": handles,
        "total": emails + phones + handles,
    }
    return scrubbed_ext, counts
