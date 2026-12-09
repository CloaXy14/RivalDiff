"""CI guard ensuring frozen replay_call1.json fixtures never drift from classify_v1."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.telemetry import estimate_messages_tokens, pack_chunks_for_classification
from app.diff.engine import run_diff
from app.ingest.demo_loader import (
    DEFAULT_SCENARIOS_DIR,
    list_scenarios,
    load_scenario,
    load_scenario_snapshots,
)
from app.llm.prompts import CLASSIFY_PROMPT_VERSION, render_classify_messages
from app.llm.providers.replay import ReplayArtifact, ReplayProvider, ReplayUsage
from app.llm.schemas import FounderPositioning


class PromptHashDriftError(ValueError):
    """Raised when a replay fixture's prompt_version or prompt_sha256 drifts."""


def compute_expected_classify_prompt_hash(scenario_id: str) -> tuple[str, str]:
    """Return (prompt_version, prompt_sha256) for a demo scenario's packed Call 1 prompt."""
    scenario = load_scenario(scenario_id)
    positioning = FounderPositioning.model_validate(scenario.positioning.model_dump())
    snapshot_pairs = load_scenario_snapshots(scenario_id)
    diff = run_diff(snapshot_pairs)
    material_chunks = [chunk for chunk in diff.chunks if chunk.material]

    base_messages, _, _ = render_classify_messages(positioning, scenario.competitor_name, [])
    base_tokens = estimate_messages_tokens(base_messages)
    included_chunks, _ = pack_chunks_for_classification(material_chunks, base_tokens)
    _, prompt_version, prompt_sha256 = render_classify_messages(
        positioning,
        scenario.competitor_name,
        included_chunks,
    )
    return prompt_version, prompt_sha256


def validate_replay_prompt_hash(artifact: ReplayArtifact, scenario_id: str) -> None:
    """Validate that a ReplayArtifact matches the current classify_v1 prompt and hash."""
    expected_version, expected_sha256 = compute_expected_classify_prompt_hash(scenario_id)
    if artifact.prompt_version != expected_version:
        raise PromptHashDriftError(
            f"Replay prompt_version drift for {scenario_id}: "
            f"expected {expected_version!r}, got {artifact.prompt_version!r}. "
            f"Re-record via: python3 scripts/record_replay.py --scenario {scenario_id}"
        )
    if artifact.prompt_sha256 != expected_sha256:
        raise PromptHashDriftError(
            f"Replay prompt_sha256 drift for {scenario_id}: "
            f"expected {expected_sha256}, got {artifact.prompt_sha256}. "
            f"Re-record via: python3 scripts/record_replay.py --scenario {scenario_id}"
        )


def discover_committed_replays(scenarios_dir: Path | None = None) -> list[tuple[str, Path]]:
    """Discover all replay_call1.json artifacts currently present on disk."""
    base_dir = (scenarios_dir or DEFAULT_SCENARIOS_DIR).resolve()
    if not base_dir.is_dir():
        return []
    discovered: list[tuple[str, Path]] = []
    seen_paths: set[Path] = set()

    for meta in list_scenarios(base_dir):
        scenario = load_scenario(meta.id, base_dir)
        if scenario.replay:
            candidate = (base_dir / scenario.id / scenario.replay).resolve()
            if candidate.is_file() and candidate not in seen_paths:
                seen_paths.add(candidate)
                discovered.append((scenario.id, candidate))

    for replay_file in sorted(base_dir.glob("*/replay_call1.json")):
        resolved = replay_file.resolve()
        if resolved not in seen_paths and not resolved.parent.name.startswith("_"):
            seen_paths.add(resolved)
            discovered.append((resolved.parent.name, resolved))

    return discovered


def test_matching_prompt_sha256_passes() -> None:
    expected_version, expected_sha256 = compute_expected_classify_prompt_hash("s1_pricing_overhaul")
    assert expected_version == CLASSIFY_PROMPT_VERSION
    assert len(expected_sha256) == 64

    artifact = ReplayArtifact(
        recorded_at="2026-12-09T12:00:00Z",
        provider="groq_gpt_oss_120b",
        model="openai/gpt-oss-120b",
        prompt_version=expected_version,
        prompt_sha256=expected_sha256,
        usage=ReplayUsage(prompt_tokens=850, completion_tokens=320, reasoning_tokens=0),
        raw_response_text='{"signals": [], "unclassified_chunk_ids": []}',
    )
    validate_replay_prompt_hash(artifact, "s1_pricing_overhaul")


def test_drifted_prompt_sha256_or_version_fails_with_rerecord_hint() -> None:
    expected_version, expected_sha256 = compute_expected_classify_prompt_hash("s1_pricing_overhaul")

    drifted_hash_artifact = ReplayArtifact(
        recorded_at="2026-12-09T12:00:00Z",
        provider="groq_gpt_oss_120b",
        model="openai/gpt-oss-120b",
        prompt_version=expected_version,
        prompt_sha256="0" * 64 if expected_sha256 != "0" * 64 else "f" * 64,
        usage=ReplayUsage(prompt_tokens=850, completion_tokens=320, reasoning_tokens=0),
        raw_response_text='{"signals": [], "unclassified_chunk_ids": []}',
    )
    with pytest.raises(PromptHashDriftError, match=r"scripts/record_replay\.py"):
        validate_replay_prompt_hash(drifted_hash_artifact, "s1_pricing_overhaul")

    wrong_version_artifact = ReplayArtifact(
        recorded_at="2026-12-09T12:00:00Z",
        provider="groq_gpt_oss_120b",
        model="openai/gpt-oss-120b",
        prompt_version="classify_v0",
        prompt_sha256=expected_sha256,
        usage=ReplayUsage(prompt_tokens=850, completion_tokens=320, reasoning_tokens=0),
        raw_response_text='{"signals": [], "unclassified_chunk_ids": []}',
    )
    with pytest.raises(PromptHashDriftError, match=r"scripts/record_replay\.py"):
        validate_replay_prompt_hash(wrong_version_artifact, "s1_pricing_overhaul")


def test_committed_replay_fixtures_match_current_classify_v1_prompt_hash() -> None:
    committed = discover_committed_replays()
    for scenario_id, replay_path in committed:
        artifact, _ = ReplayProvider.load(replay_path)
        validate_replay_prompt_hash(artifact, scenario_id)
