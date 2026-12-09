"""Deterministic HTML boilerplate removal and structured block extraction."""

from __future__ import annotations

import hashlib
import re
import urllib.parse
from typing import Literal

from bs4 import BeautifulSoup
from bs4.element import Comment, NavigableString, PageElement, Tag
from pydantic import BaseModel, Field

from app.diff.noise import NoiseRule, is_droppable_key, load_noise_rules, make_comparison_key
from app.diff.normalize import normalize

BlockKind = Literal["heading", "price", "cta", "bullet", "table_row", "paragraph", "nav"]

BLOCK_TAGS: frozenset[str] = frozenset(
    {
        "div",
        "p",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "ul",
        "ol",
        "li",
        "table",
        "tr",
        "blockquote",
        "nav",
        "section",
        "article",
        "dl",
        "dd",
        "dt",
    }
)

HEADING_TAGS: frozenset[str] = frozenset({"h1", "h2", "h3", "h4"})

E1_TAGS: frozenset[str] = frozenset(
    {
        "script",
        "style",
        "noscript",
        "template",
        "svg",
        "canvas",
        "iframe",
        "object",
        "embed",
        "input",
        "select",
        "textarea",
        "meta",
        "link",
    }
)

_DISPLAY_NONE_RE = re.compile(r"display\s*:\s*none", re.IGNORECASE)
_E3_RE = re.compile(
    r"(?:cookie|consent|gdpr|onetrust|cc-banner|cmp-|newsletter|subscribe"
    r"|chat-widget|intercom|crisp|hubspot-messages|drift|toast|modal-backdrop)",
    re.IGNORECASE,
)
_E4_RE = re.compile(
    r"(?:testimonial|review|quote-author|author|team-member|avatar|byline)",
    re.IGNORECASE,
)
_BLOCKQUOTE_ATTRIBUTION_RE = re.compile(r"^[—–-]\s?[A-ZÀ-ÖØ-Þ]", re.MULTILINE)
_CTA_CLASS_RE = re.compile(r"(?:btn|button|cta)", re.IGNORECASE)
_PRICE_CLASS_RE = re.compile(r"(?:price|amount|cost|tarif)", re.IGNORECASE)
CURRENCY_RE = re.compile(
    r"(?:[€$£]\s?\d|\d[\d.,\s]*\s?(?:€|EUR|USD|GBP)\b"
    r"|\bfree\b|\bgratuit\b|custom pricing|contact sales)",
    re.IGNORECASE,
)

_MAX_PARAGRAPH_CHARS = 1200


class Block(BaseModel):
    """Structured content block extracted from an HTML snapshot."""

    block_id: str
    url: str
    section_path: list[str]
    kind: BlockKind
    text: str
    key: str
    href_path: str | None = None


class ExtractionResult(BaseModel):
    """Result of boilerplate stripping and block extraction for a single HTML document."""

    url: str
    blocks: list[Block]
    low_content: bool
    total_text_chars: int
    lang: str | None = None
    removed_boilerplate: dict[str, list[str]] = Field(default_factory=dict)
    raw_texts: dict[str, str] = Field(default_factory=dict)
    cta_raw_hrefs: dict[str, str] = Field(default_factory=dict)


def _attr_str(tag: Tag, name: str) -> str:
    value = tag.get(name)
    if value is None:
        return ""
    if isinstance(value, list):
        return " ".join(str(item) for item in value)
    return str(value)


def _is_tag_alive(tag: Tag) -> bool:
    return not tag.decomposed and tag.parent is not None


def _strip_e1(soup: BeautifulSoup) -> list[str]:
    signatures: list[str] = []
    targets = [tag for tag in soup.find_all(list(E1_TAGS)) if isinstance(tag, Tag)]
    for tag in targets:
        if not _is_tag_alive(tag):
            continue
        name_attr = normalize(_attr_str(tag, "name"))
        src_attr = normalize(_attr_str(tag, "src"))
        value_attr = normalize(_attr_str(tag, "value"))
        content_attr = normalize(_attr_str(tag, "content"))
        inner_norm = normalize(tag.get_text(" ", strip=True))
        text_hash = (
            hashlib.sha256(inner_norm.encode("utf-8")).hexdigest()[:12] if inner_norm else ""
        )
        signatures.append(
            f"{tag.name}:{name_attr}:{src_attr}:{value_attr}:{content_attr}:{text_hash}"
        )
        tag.decompose()
    return signatures


def _is_e2_target(tag: Tag) -> bool:
    if tag.name == "footer":
        return tag.find_parent("blockquote") is None
    if _attr_str(tag, "role").strip().lower() == "contentinfo":
        return True
    if _attr_str(tag, "aria-hidden").strip().lower() == "true":
        return True
    if tag.has_attr("hidden"):
        return True
    return bool(_DISPLAY_NONE_RE.search(_attr_str(tag, "style")))


def _strip_e2(soup: BeautifulSoup) -> list[str]:
    removed: list[str] = []
    targets = [tag for tag in soup.find_all(True) if isinstance(tag, Tag) and _is_e2_target(tag)]
    for tag in targets:
        if not _is_tag_alive(tag):
            continue
        text = normalize(tag.get_text(" ", strip=True))
        if text:
            removed.append(text)
        tag.decompose()
    return removed


def _is_e3_target(tag: Tag) -> bool:
    return bool(_E3_RE.search(_attr_str(tag, "id")) or _E3_RE.search(_attr_str(tag, "class")))


def _strip_e3(soup: BeautifulSoup) -> list[str]:
    removed: list[str] = []
    targets = [tag for tag in soup.find_all(True) if isinstance(tag, Tag) and _is_e3_target(tag)]
    for tag in targets:
        if not _is_tag_alive(tag):
            continue
        text = normalize(tag.get_text(" ", strip=True))
        if text:
            removed.append(text)
        tag.decompose()
    return removed


def _is_e4_target(tag: Tag) -> bool:
    if _E4_RE.search(_attr_str(tag, "id")) or _E4_RE.search(_attr_str(tag, "class")):
        return True
    if tag.name == "blockquote":
        multiline_text = tag.get_text("\n", strip=True)
        return bool(_BLOCKQUOTE_ATTRIBUTION_RE.search(multiline_text))
    return False


def _strip_e4(soup: BeautifulSoup) -> None:
    targets = [tag for tag in soup.find_all(True) if isinstance(tag, Tag) and _is_e4_target(tag)]
    for tag in targets:
        if not _is_tag_alive(tag):
            continue
        tag.decompose()


def _has_block_descendant(tag: Tag) -> bool:
    return tag.find(list(BLOCK_TAGS)) is not None


def _is_cta_element(tag: Tag) -> bool:
    tag_name = tag.name.lower()
    classes = _attr_str(tag, "class")
    role = _attr_str(tag, "role").strip().lower()
    if _PRICE_CLASS_RE.search(classes):
        return False
    if tag_name == "button":
        return True
    return (tag_name == "a" or role == "button") and (
        bool(_CTA_CLASS_RE.search(classes)) or role == "button"
    )


def _has_cta_descendant(tag: Tag) -> bool:
    return any(_is_cta_element(desc) for desc in tag.find_all(True) if isinstance(desc, Tag))


def _extract_nav_text(nav_tag: Tag) -> str:
    item_texts: list[str] = []
    for item in nav_tag.find_all(["a", "button", "li"]):
        if not isinstance(item, Tag):
            continue
        if item.name == "li" and item.find(["a", "button", "li"]) is not None:
            continue
        if item.name in ("a", "button") and item.find(["a", "button"]) is not None:
            continue
        norm = normalize(item.get_text(" ", strip=True))
        if norm:
            item_texts.append(norm)
    if not item_texts:
        item_texts = [normalize(s) for s in nav_tag.stripped_strings if normalize(s)]
    return " · ".join(item_texts)


def _collect_li_own_strings(node: PageElement, chunks: list[str]) -> None:
    for child in node.children if isinstance(node, Tag) else []:
        if isinstance(child, Comment):
            continue
        if isinstance(child, NavigableString):
            chunks.append(str(child))
        elif isinstance(child, Tag):
            if child.name in ("ul", "ol", "li"):
                continue
            if child.name == "br":
                chunks.append("\n")
            else:
                _collect_li_own_strings(child, chunks)


def _extract_li_own_texts(li_tag: Tag) -> tuple[str, str]:
    """Return (normalized_own_text, raw_own_text) excluding nested list subtrees."""
    if li_tag.find(["ul", "ol", "li"]) is None:
        raw_text = li_tag.get_text().strip()
        norm_text = normalize(li_tag.get_text(" ", strip=True))
        return norm_text, raw_text
    chunks: list[str] = []
    _collect_li_own_strings(li_tag, chunks)
    raw_text = "".join(chunks).strip()
    norm_text = normalize(" ".join(part.strip() for part in chunks if part.strip()))
    return norm_text, raw_text


def _extract_table_row_text(tr_tag: Tag) -> str:
    cells = [
        cell for cell in tr_tag.find_all(["th", "td"], recursive=False) if isinstance(cell, Tag)
    ]
    if not cells:
        cells = [
            cell
            for cell in tr_tag.find_all(["th", "td"])
            if isinstance(cell, Tag) and cell.find_parent("tr") == tr_tag
        ]
    cell_texts = [normalize(cell.get_text(" ", strip=True)) for cell in cells]
    return " | ".join(text for text in cell_texts if text)


def _extract_cta_href(tag: Tag) -> tuple[str | None, str | None]:
    raw_href = _attr_str(tag, "href").strip()
    if not raw_href or raw_href.startswith("#") or raw_href.lower().startswith("javascript:"):
        return None, None
    parsed_path = urllib.parse.urlsplit(raw_href).path
    return parsed_path or "/", raw_href


def extract_blocks(
    html: str,
    url: str,
    rules: list[NoiseRule] | None = None,
) -> ExtractionResult:
    """Strip E1-E4 boilerplate from HTML and extract deterministic ordered Block objects."""
    active_rules = load_noise_rules() if rules is None else rules
    soup = BeautifulSoup(html, "lxml")

    html_tag = soup.find("html")
    raw_lang = _attr_str(html_tag, "lang") if isinstance(html_tag, Tag) else ""
    lang = normalize(raw_lang) or None

    removed_boilerplate: dict[str, list[str]] = {
        "E1": _strip_e1(soup),
        "E2": _strip_e2(soup),
        "E3": _strip_e3(soup),
    }
    _strip_e4(soup)

    url_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()
    url_prefix = url_hash[:6]

    heading_stack: list[tuple[int, str]] = []
    seen_section_keys: set[tuple[tuple[str, ...], str]] = set()
    blocks: list[Block] = []
    raw_texts: dict[str, str] = {}
    cta_raw_hrefs: dict[str, str] = {}

    def emit_candidate(
        kind: BlockKind,
        norm_text: str,
        raw_text: str,
        *,
        href_path: str | None = None,
        raw_href: str | None = None,
    ) -> None:
        if not norm_text:
            return
        key = make_comparison_key(norm_text, kind=kind, rules=active_rules)
        if is_droppable_key(key):
            return
        section_path = [heading for _, heading in heading_stack]
        dedupe_key = (tuple(section_path), key)
        if dedupe_key in seen_section_keys:
            return
        seen_section_keys.add(dedupe_key)

        block_id = f"{url_prefix}-{len(blocks):04d}"
        blocks.append(
            Block(
                block_id=block_id,
                url=url,
                section_path=section_path,
                kind=kind,
                text=norm_text,
                key=key,
                href_path=href_path,
            )
        )
        raw_texts[block_id] = raw_text
        if kind == "cta" and raw_href is not None:
            cta_raw_hrefs[block_id] = raw_href

    def walk(node: Tag) -> None:
        for child in node.children:
            if not isinstance(child, Tag):
                continue

            tag_name = child.name.lower()
            classes = _attr_str(child, "class")

            # 1. nav (E5)
            if tag_name == "nav":
                nav_text = _extract_nav_text(child)
                emit_candidate("nav", nav_text, child.get_text().strip())
                continue

            # 2. heading (h1-h4)
            if tag_name in HEADING_TAGS:
                norm_text = normalize(child.get_text(" ", strip=True))
                if norm_text:
                    level = int(tag_name[1])
                    while heading_stack and heading_stack[-1][0] >= level:
                        heading_stack.pop()
                    heading_stack.append((level, norm_text))
                    emit_candidate("heading", norm_text, child.get_text().strip())
                continue

            # 3. cta (checked before price so "Get started free" buttons stay cta)
            norm_text = normalize(child.get_text(" ", strip=True))
            if _is_cta_element(child) and len(norm_text) <= 60:
                href_path, raw_href = _extract_cta_href(child)
                emit_candidate(
                    "cta",
                    norm_text,
                    child.get_text().strip(),
                    href_path=href_path,
                    raw_href=raw_href,
                )
                continue

            # 4. price (leaf element only so .price-box / .hero-actions containers recurse)
            if (
                tag_name != "tr"
                and not _has_block_descendant(child)
                and not _has_cta_descendant(child)
                and len(norm_text) <= 80
                and (bool(_PRICE_CLASS_RE.search(classes)) or bool(CURRENCY_RE.search(norm_text)))
            ):
                emit_candidate("price", norm_text, child.get_text().strip())
                continue

            # 5. bullet (li)
            if tag_name == "li":
                has_nested_list = child.find(["ul", "ol", "li"]) is not None
                li_norm, li_raw = _extract_li_own_texts(child)
                if len(li_norm) <= 300:
                    emit_candidate("bullet", li_norm, li_raw)
                    if has_nested_list:
                        for sub in child.children:
                            if isinstance(sub, Tag) and sub.name.lower() in ("ul", "ol"):
                                walk(sub)
                    continue

            # 6. table_row (tr)
            if tag_name == "tr":
                row_text = _extract_table_row_text(child)
                emit_candidate("table_row", row_text, child.get_text().strip())
                continue

            # 7. paragraph (p, dd, or leaf div without block or CTA descendants)
            is_para_tag = (tag_name in ("p", "dd") and not _has_cta_descendant(child)) or (
                tag_name == "div"
                and not _has_block_descendant(child)
                and not _has_cta_descendant(child)
            )
            if is_para_tag and len(norm_text) >= 20:
                emit_candidate(
                    "paragraph",
                    norm_text[:_MAX_PARAGRAPH_CHARS],
                    child.get_text().strip(),
                )
                continue

            walk(child)

    root = soup.body if soup.body is not None else soup
    walk(root)

    total_text_chars = sum(len(block.text) for block in blocks)
    low_content = total_text_chars < 300 or len(blocks) < 8

    return ExtractionResult(
        url=url,
        blocks=blocks,
        low_content=low_content,
        total_text_chars=total_text_chars,
        lang=lang,
        removed_boilerplate=removed_boilerplate,
        raw_texts=raw_texts,
        cta_raw_hrefs=cta_raw_hrefs,
    )
