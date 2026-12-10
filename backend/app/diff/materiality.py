"""Deterministic materiality scoring, number normalization, and lexicon matching."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal, Protocol

import yaml
from pydantic import BaseModel

from app.diff.align import RawChange
from app.diff.noise import mask_text

DEFAULT_LEXICON_PATH = Path(__file__).resolve().parents[1] / "config" / "lexicon.yaml"

KIND_WEIGHTS: dict[str, float] = {
    "price": 1.0,
    "table_row": 0.8,
    "heading": 0.7,
    "cta": 0.7,
    "bullet": 0.5,
    "paragraph": 0.35,
    "nav": 0.3,
}
MATERIALITY_THRESHOLD: float = 0.45
SMALL_EDIT_MAGNITUDE_CUTOFF: float = 0.08
NUMBER_WEIGHT: float = 0.6
KEYWORD_WEIGHT: float = 0.4
MAX_SCORE: float = 2.0

_NUMBER_TOKEN_RE = re.compile(r"\d+(?:[.,\s]\d{3})*(?:[.,]\d+)?")
_THOUSANDS_SEP_RE = re.compile(r"[.,\s](?=\d{3}(?!\d))")


class MaterialityScore(BaseModel):
    """Deterministic materiality scoring breakdown for a single block change."""

    score: float
    numeric_delta: bool
    keyword_delta: bool
    keywords_added: list[str]
    keywords_removed: list[str]
    material: bool


class _ChunkTextProtocol(Protocol):
    @property
    def chunk_id(self) -> str: ...
    @property
    def before_text(self) -> str: ...
    @property
    def after_text(self) -> str: ...


@lru_cache(maxsize=16)
def _load_lexicon_section_cached(
    resolved_path: str,
    mtime_ns: int,
    section: str,
) -> tuple[str, ...]:
    del mtime_ns  # Used only for cache invalidation when lexicon.yaml changes.
    raw = yaml.safe_load(Path(resolved_path).read_text(encoding="utf-8")) or {}
    terms = raw.get(section, [])
    return tuple(str(term) for term in terms if str(term).strip())


def load_commercial_keywords(path: Path | None = None) -> list[str]:
    """Load commercial lexicon terms from YAML."""
    target = (path or DEFAULT_LEXICON_PATH).resolve()
    stat = target.stat()
    return list(_load_lexicon_section_cached(str(target), stat.st_mtime_ns, "commercial_keywords"))


def load_promo_keywords(path: Path | None = None) -> list[str]:
    """Load promotional keyword terms from lexicon YAML."""
    target = (path or DEFAULT_LEXICON_PATH).resolve()
    stat = target.stat()
    return list(_load_lexicon_section_cached(str(target), stat.st_mtime_ns, "promo_keywords"))


def find_promo_chunk_ids(
    chunks: Sequence[_ChunkTextProtocol],
    promo_keywords: list[str] | None = None,
    *,
    path: Path | None = None,
) -> list[str]:
    """Return chunk IDs whose before_text or after_text matches any promo keyword."""
    active_keywords = load_promo_keywords(path=path) if promo_keywords is None else promo_keywords
    if not active_keywords:
        return []
    matched: list[str] = []
    for chunk in chunks:
        if extract_keywords(chunk.before_text, keywords=active_keywords) or extract_keywords(
            chunk.after_text, keywords=active_keywords
        ):
            matched.append(chunk.chunk_id)
    return matched


@lru_cache(maxsize=512)
def _compile_keyword_pattern(keyword_casefold: str) -> re.Pattern[str]:
    return re.compile(r"\b" + re.escape(keyword_casefold) + r"\b")


def extract_normalized_numbers(text: str, mask_first: bool = True) -> Counter[Decimal]:
    """Extract normalized numeric values, excluding masked volatile tokens when mask_first=True."""
    if not text:
        return Counter()
    source = mask_text(text)[0] if mask_first else text
    numbers: Counter[Decimal] = Counter()
    for match in _NUMBER_TOKEN_RE.finditer(source):
        token = match.group(0)
        without_thousands = _THOUSANDS_SEP_RE.sub("", token)
        canonical = without_thousands.replace(",", ".")
        numbers[Decimal(canonical).normalize()] += 1
    return numbers


def extract_keywords(text: str, keywords: list[str] | None = None) -> set[str]:
    """Return commercial lexicon terms matched with word boundaries on casefolded text."""
    if not text:
        return set()
    active_keywords = load_commercial_keywords() if keywords is None else keywords
    lowered = text.casefold()
    found: set[str] = set()
    for keyword in active_keywords:
        kw_cf = keyword.casefold()
        if _compile_keyword_pattern(kw_cf).search(lowered):
            found.add(kw_cf)
    return found


def score_texts(
    kind: str,
    op: Literal["added", "removed", "modified"],
    before_text: str,
    after_text: str,
    similarity: float = 0.0,
    keywords: list[str] | None = None,
) -> MaterialityScore:
    """Compute deterministic materiality score directly from block metadata and texts."""
    active_keywords = load_commercial_keywords() if keywords is None else keywords
    magnitude = (1.0 - similarity) if op == "modified" else 1.0
    weight = KIND_WEIGHTS.get(kind, 0.35)

    delta_num = extract_normalized_numbers(before_text) != extract_normalized_numbers(after_text)

    before_kws = extract_keywords(before_text, keywords=active_keywords)
    after_kws = extract_keywords(after_text, keywords=active_keywords)
    keywords_added = sorted(after_kws - before_kws)
    keywords_removed = sorted(before_kws - after_kws)
    delta_kw = bool(keywords_added or keywords_removed)

    raw_score = weight * magnitude + NUMBER_WEIGHT * int(delta_num) + KEYWORD_WEIGHT * int(delta_kw)
    score = round(min(MAX_SCORE, raw_score), 4)
    small_non_semantic_edit = (
        magnitude < SMALL_EDIT_MAGNITUDE_CUTOFF and not delta_num and not delta_kw
    )
    material = (score >= MATERIALITY_THRESHOLD) and not small_non_semantic_edit

    return MaterialityScore(
        score=score,
        numeric_delta=delta_num,
        keyword_delta=delta_kw,
        keywords_added=keywords_added,
        keywords_removed=keywords_removed,
        material=material,
    )


def score_change(
    change: RawChange,
    keywords: list[str] | None = None,
) -> MaterialityScore:
    """Compute deterministic materiality score for a RawChange."""
    before_text = change.before.text if change.before is not None else ""
    after_text = change.after.text if change.after is not None else ""

    if change.after is not None:
        kind = change.after.kind
    elif change.before is not None:
        kind = change.before.kind
    else:
        raise ValueError("RawChange must contain before or after block")

    return score_texts(
        kind=kind,
        op=change.op,
        before_text=before_text,
        after_text=after_text,
        similarity=change.similarity,
        keywords=keywords,
    )
