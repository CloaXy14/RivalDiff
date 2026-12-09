#!/usr/bin/env python3
"""Offline deterministic token baseline comparing naive full-page prompts vs RivalDiff diff-only."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.telemetry import (  # noqa: E402
    compute_frugality,
    estimate_messages_tokens,
    pack_chunks_for_classification,
)
from app.diff.engine import run_diff  # noqa: E402
from app.ingest.demo_loader import (  # noqa: E402
    DEFAULT_SCENARIOS_DIR,
    list_scenarios,
    load_scenario,
    load_scenario_snapshots,
)
from app.llm.prompts import render_classify_messages  # noqa: E402
from app.llm.schemas import FounderPositioning  # noqa: E402


def _load_raw_html_pairs(
    scenario_id: str,
    *,
    scenarios_dir: Path | None = None,
) -> list[tuple[str, str]]:
    base_dir = (scenarios_dir or DEFAULT_SCENARIOS_DIR).resolve()
    scenario = load_scenario(scenario_id, scenarios_dir=base_dir)
    scenario_dir = (base_dir / scenario.id).resolve()
    pairs: list[tuple[str, str]] = []
    for url in scenario.urls:
        snap = scenario.snapshots[url]
        before_html = (scenario_dir / snap.t_minus_1).read_text(encoding="utf-8")
        after_html = (scenario_dir / snap.t0).read_text(encoding="utf-8")
        pairs.append((before_html, after_html))
    return pairs


def compute_scenario_baseline(
    scenario_id: str,
    *,
    scenarios_dir: Path | None = None,
) -> dict[str, Any]:
    """Compute offline frugality baseline metrics for a single demo scenario (0 LLM tokens)."""
    base_dir = (scenarios_dir or DEFAULT_SCENARIOS_DIR).resolve()
    scenario = load_scenario(scenario_id, scenarios_dir=base_dir)
    snapshot_pairs = load_scenario_snapshots(scenario.id, scenarios_dir=base_dir)
    raw_html_pairs = _load_raw_html_pairs(scenario.id, scenarios_dir=base_dir)

    diff = run_diff(snapshot_pairs)
    material_chunks = [chunk for chunk in diff.chunks if chunk.material]
    positioning = FounderPositioning.model_validate(scenario.positioning.model_dump())
    positioning_json = positioning.model_dump_json()

    if diff.short_circuit:
        sys_msgs, _, _ = render_classify_messages(positioning, scenario.competitor_name, [])
        frugality = compute_frugality(
            sys_msgs[0].content,
            positioning_json,
            snapshot_pairs,
            raw_html_pairs,
            "",
            short_circuit=True,
        )
        included_count = 0
    else:
        base_messages, _, _ = render_classify_messages(positioning, scenario.competitor_name, [])
        base_tokens = estimate_messages_tokens(base_messages)
        included_chunks, _ = pack_chunks_for_classification(material_chunks, base_tokens)
        messages, _, _ = render_classify_messages(
            positioning,
            scenario.competitor_name,
            included_chunks,
        )
        frugality = compute_frugality(
            messages[0].content,
            positioning_json,
            snapshot_pairs,
            raw_html_pairs,
            messages[1].content,
            short_circuit=False,
        )
        included_count = len(included_chunks)

    return {
        "scenario_id": scenario.id,
        "short_circuit": diff.short_circuit,
        "raw_changed_blocks": diff.raw_changed_blocks,
        "material_chunks": len(material_chunks),
        "included_chunks": included_count,
        "naive_tokens_clean": frugality.naive_tokens_clean,
        "naive_tokens_raw_html": frugality.naive_tokens_raw_html,
        "diff_prompt_tokens_est": frugality.diff_prompt_tokens_est,
        "saved_pct_clean": frugality.saved_pct_clean,
        "saved_pct_raw": frugality.saved_pct_raw,
    }


def compute_baselines(
    scenario_selector: str = "all",
    *,
    scenarios_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Compute offline baseline metrics for 'all' scenarios or a single scenario ID/alias."""
    base_dir = (scenarios_dir or DEFAULT_SCENARIOS_DIR).resolve()
    cleaned = scenario_selector.strip()
    if cleaned.lower() == "all":
        metas = list_scenarios(scenarios_dir=base_dir)
        return [compute_scenario_baseline(meta.id, scenarios_dir=base_dir) for meta in metas]
    return [compute_scenario_baseline(cleaned, scenarios_dir=base_dir)]


def _format_table(rows: Sequence[dict[str, Any]]) -> str:
    headers = [
        "scenario_id",
        "short_circuit",
        "raw_blk",
        "mat_chk",
        "inc_chk",
        "naive_clean",
        "naive_raw",
        "diff_est",
        "saved_clean",
        "saved_raw",
    ]
    formatted_rows = [
        [
            str(r["scenario_id"]),
            str(r["short_circuit"]).lower(),
            str(r["raw_changed_blocks"]),
            str(r["material_chunks"]),
            str(r["included_chunks"]),
            str(r["naive_tokens_clean"]),
            str(r["naive_tokens_raw_html"]),
            str(r["diff_prompt_tokens_est"]),
            f"{r['saved_pct_clean'] * 100:.2f}%",
            f"{r['saved_pct_raw'] * 100:.2f}%",
        ]
        for r in rows
    ]
    widths = [
        max(len(headers[col]), *(len(row[col]) for row in formatted_rows))
        for col in range(len(headers))
    ]
    sep = "  "
    lines = [
        sep.join(headers[col].ljust(widths[col]) for col in range(len(headers))),
        sep.join("-" * widths[col] for col in range(len(headers))),
    ]
    for row in formatted_rows:
        lines.append(
            sep.join(
                row[col].ljust(widths[col]) if col <= 1 else row[col].rjust(widths[col])
                for col in range(len(headers))
            )
        )
    return "\n".join(lines)


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compute offline o200k_base token frugality baseline (0 LLM tokens)."
    )
    parser.add_argument(
        "--scenario",
        default="all",
        help="Scenario alias/ID (s1, s2, s3, full ID) or 'all' (default: all).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON array instead of a formatted table.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning 0 on success and 1 on invalid scenario."""
    args = _parse_args(argv)
    try:
        rows = compute_baselines(args.scenario)
    except (ValueError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print(_format_table(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
