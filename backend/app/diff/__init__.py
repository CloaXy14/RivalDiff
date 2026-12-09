"""Deterministic, zero-token text normalization and diff helpers."""

from app.diff.noise import (
    NoiseRule,
    explain_noise_rules,
    is_droppable_key,
    load_noise_rules,
    make_comparison_key,
    mask_text,
)
from app.diff.normalize import DASHES_TABLE, QUOTES_TABLE, ZERO_WIDTH_TABLE, normalize

__all__ = [
    "DASHES_TABLE",
    "NoiseRule",
    "QUOTES_TABLE",
    "ZERO_WIDTH_TABLE",
    "explain_noise_rules",
    "is_droppable_key",
    "load_noise_rules",
    "make_comparison_key",
    "mask_text",
    "normalize",
]
