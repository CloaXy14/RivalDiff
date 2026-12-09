"""Deterministic noise-masking rules and comparison-key helpers."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, PrivateAttr

from app.diff.normalize import normalize

DEFAULT_NOISE_RULES_PATH = Path(__file__).resolve().parents[1] / "config" / "noise_rules.yaml"

_N08_KINDS: frozenset[str] = frozenset({"heading", "cta"})
_WRAPPING_QUOTES_RE = re.compile(r"""^(['"])(.*)\1$""")
_TRAILING_PUNCT_RE = re.compile(r"[.!\u2026]+$")
_MULTI_SPACE_RE = re.compile(r"\s+")


class NoiseRule(BaseModel):
    """Single regex-based noise-masking rule loaded from noise_rules.yaml."""

    id: str
    name: str
    replacement: str
    patterns: list[str] = Field(default_factory=list)
    _compiled: list[re.Pattern[str]] = PrivateAttr(default_factory=list)

    def model_post_init(self, __context: Any) -> None:
        flags = re.IGNORECASE | (re.MULTILINE if self.id == "N07" else 0)
        self._compiled = [re.compile(pattern, flags) for pattern in self.patterns]

    @property
    def compiled_patterns(self) -> list[re.Pattern[str]]:
        """Compiled Python stdlib regex patterns for this rule."""
        return self._compiled


@lru_cache(maxsize=16)
def _load_noise_rules_cached(resolved_path: str, mtime_ns: int) -> tuple[NoiseRule, ...]:
    del mtime_ns  # Used strictly to invalidate cache entries when YAML changes on disk.
    raw = yaml.safe_load(Path(resolved_path).read_text(encoding="utf-8")) or {}
    rule_dicts = raw.get("rules", [])
    return tuple(NoiseRule.model_validate(item) for item in rule_dicts)


def load_noise_rules(path: Path | None = None) -> list[NoiseRule]:
    """Load and compile noise rules from YAML."""
    target = (path or DEFAULT_NOISE_RULES_PATH).resolve()
    stat = target.stat()
    return list(_load_noise_rules_cached(str(target), stat.st_mtime_ns))


def _apply_n08(text: str) -> str:
    """Strip wrapping matching quotes and trailing punctuation on headings/CTAs."""
    current = text.strip()
    while True:
        prev = current
        current = _TRAILING_PUNCT_RE.sub("", current).strip()
        match = _WRAPPING_QUOTES_RE.match(current)
        if match:
            current = match.group(2).strip()
        current = _TRAILING_PUNCT_RE.sub("", current).strip()
        if current == prev:
            break
    return _MULTI_SPACE_RE.sub(" ", current).strip()


def _mask_text_internal(
    text: str,
    kind: str | None,
    rules: list[NoiseRule],
    *,
    apply_n08: bool,
) -> tuple[str, list[str]]:
    current = normalize(text)
    triggered: list[str] = []

    for rule in rules:
        rule_count = 0
        for pattern in rule.compiled_patterns:
            current, replaced = pattern.subn(rule.replacement, current)
            rule_count += replaced
        if rule_count > 0:
            triggered.append(rule.id)

    current = _MULTI_SPACE_RE.sub(" ", current).strip()

    if apply_n08 and kind in _N08_KINDS:
        cleaned = _apply_n08(current)
        if cleaned != current:
            triggered.append("N08")
            current = cleaned

    return current, triggered


def mask_text(
    text: str,
    kind: str | None = None,
    rules: list[NoiseRule] | None = None,
) -> tuple[str, list[str]]:
    """Normalize text and apply noise-masking rules N07..N09 (plus N08 for heading/cta)."""
    active_rules = load_noise_rules() if rules is None else rules
    return _mask_text_internal(text, kind=kind, rules=active_rules, apply_n08=True)


def make_comparison_key(
    text: str,
    kind: str | None = None,
    rules: list[NoiseRule] | None = None,
) -> str:
    """Return casefolded masked comparison key for deterministic block alignment."""
    masked, _ = mask_text(text, kind=kind, rules=rules)
    return masked.casefold()


def is_droppable_key(key: str) -> bool:
    """Return True if a masked comparison key is empty, pure punctuation, or < 3 chars."""
    return len(key) < 3 or not any(ch.isalnum() for ch in key)


def explain_noise_rules(
    before_text: str,
    after_text: str,
    kind: str,
    rules: list[NoiseRule] | None = None,
) -> list[str]:
    """Identify which noise rules caused two differing texts to share a comparison key."""
    active_rules = load_noise_rules() if rules is None else rules
    if before_text == after_text:
        return []

    explained: list[str] = []

    for candidate in active_rules:
        subset = [rule for rule in active_rules if rule.id != candidate.id]
        before_masked, _ = _mask_text_internal(before_text, kind=kind, rules=subset, apply_n08=True)
        after_masked, _ = _mask_text_internal(after_text, kind=kind, rules=subset, apply_n08=True)
        if before_masked.casefold() != after_masked.casefold():
            explained.append(candidate.id)

    if kind in _N08_KINDS:
        before_no_n08, _ = _mask_text_internal(
            before_text,
            kind=kind,
            rules=active_rules,
            apply_n08=False,
        )
        after_no_n08, _ = _mask_text_internal(
            after_text,
            kind=kind,
            rules=active_rules,
            apply_n08=False,
        )
        if before_no_n08.casefold() != after_no_n08.casefold():
            explained.append("N08")

    if not explained:
        if before_text.casefold() == after_text.casefold():
            return ["N08"] if kind in _N08_KINDS else ["normalize"]
        _, before_triggered = mask_text(before_text, kind=kind, rules=active_rules)
        _, after_triggered = mask_text(after_text, kind=kind, rules=active_rules)
        shared = [rule_id for rule_id in before_triggered if rule_id in after_triggered]
        if shared:
            return list(dict.fromkeys(shared))
        combined = list(dict.fromkeys(before_triggered + after_triggered))
        if combined:
            return combined

    return explained
