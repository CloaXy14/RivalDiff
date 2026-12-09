"""Display-safe Unicode and whitespace normalization (zero tokens)."""

import re
import unicodedata

ZERO_WIDTH_TABLE: dict[int, int | None] = str.maketrans("", "", "\u200b\u200c\u200d\ufeff")

QUOTES_TABLE: dict[int, str] = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
    }
)

DASHES_TABLE: dict[int, str] = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
    }
)

_WHITESPACE_RE = re.compile(r"\s+")


def normalize(s: str) -> str:
    """Normalize Unicode compatibility forms, zero-width chars, quotes, dashes, and whitespace."""
    s = unicodedata.normalize("NFKC", s)
    s = s.translate(ZERO_WIDTH_TABLE)
    s = s.replace("\u00a0", " ")
    s = s.translate(QUOTES_TABLE)
    s = s.translate(DASHES_TABLE)
    # Re-run NFKC after stripping zero-width characters so base+combining pairs stabilize
    # and normalize() remains strictly idempotent across arbitrary Unicode inputs.
    s = unicodedata.normalize("NFKC", s)
    s = _WHITESPACE_RE.sub(" ", s).strip()
    return s
