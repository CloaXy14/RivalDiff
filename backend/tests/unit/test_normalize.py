"""Unit and property tests for deterministic text normalization."""

import ast
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from app.diff.normalize import DASHES_TABLE, QUOTES_TABLE, ZERO_WIDTH_TABLE, normalize


@given(st.text())
def test_normalize_idempotent(value: str) -> None:
    once = normalize(value)
    twice = normalize(once)
    assert once == twice


def test_normalize_nfkc_and_ellipsis() -> None:
    assert normalize("ﬁle²  Ｈｅｌｌｏ…") == "file2 Hello..."


def test_normalize_zero_width_and_combining_stability() -> None:
    raw = "Pro\u200bduct\u200c \u200dName\ufeff"
    assert normalize(raw) == "Product Name"
    # Base char + zero-width + combining acute must stabilize on the first call.
    tricky = "a\u200b\u0301"
    assert normalize(normalize(tricky)) == normalize(tricky)
    assert ZERO_WIDTH_TABLE[ord("\u200b")] is None


def test_normalize_nbsp_smart_quotes_dashes_and_whitespace() -> None:
    raw = "  \u201cStandups\u00a0that\tdon\u2019t\ninterrupt\u201d\u2014v4.2\u2013beta  "
    assert normalize(raw) == '"Standups that don\'t interrupt"-v4.2-beta'
    assert QUOTES_TABLE[ord("\u201c")] == '"'
    assert DASHES_TABLE[ord("\u2014")] == "-"


def test_diff_package_imports_no_llm_modules() -> None:
    diff_dir = Path(__file__).resolve().parents[2] / "app" / "diff"
    forbidden = ("httpx", "openai", "anthropic", "app.llm")
    for py_file in diff_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not any(
                        alias.name == bad or alias.name.startswith(f"{bad}.") for bad in forbidden
                    ), f"{py_file.name} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not any(
                    node.module == bad or node.module.startswith(f"{bad}.") for bad in forbidden
                ), f"{py_file.name} imports from {node.module}"
