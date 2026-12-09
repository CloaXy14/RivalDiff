"""Golden diff tests locking S1-S3 deterministic outputs, short-circuit, and determinism."""

from __future__ import annotations

import hashlib
import json
import sys

from app.diff.engine import DiffResult, run_diff
from app.ingest.demo_loader import DEFAULT_SCENARIOS_DIR, load_scenario_snapshots


def _serialize_diff(result: DiffResult) -> str:
    return json.dumps(result.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def _assert_matches_golden(scenario_dir_name: str) -> DiffResult:
    snapshots = load_scenario_snapshots(scenario_dir_name)
    result = run_diff(snapshots)
    actual_serialized = _serialize_diff(result)
    golden_path = DEFAULT_SCENARIOS_DIR / scenario_dir_name / "expected_diff.json"
    expected_serialized = golden_path.read_text(encoding="utf-8")
    assert actual_serialized == expected_serialized
    return result


def test_golden_s1() -> None:
    result = _assert_matches_golden("s1_pricing_overhaul")
    assert result.short_circuit is False
    assert len(result.material_chunk_ids) == 16


def test_golden_s2() -> None:
    result = _assert_matches_golden("s2_enterprise_pivot")
    assert result.short_circuit is False
    assert len(result.material_chunk_ids) == 32


def test_golden_s3() -> None:
    result = _assert_matches_golden("s3_noise_only")
    assert result.short_circuit is True
    assert result.material_chunk_ids == []


def test_s3_short_circuit() -> None:
    forbidden_modules = ("app.llm", "httpx", "openai", "anthropic")
    before_modules = set(sys.modules)

    result = run_diff(load_scenario_snapshots("s3_noise_only"))

    assert result.short_circuit is True
    assert result.material_chunk_ids == []
    for expected_rule in ("E1", "E2", "E3", "N01", "N04", "N07", "N09", "normalize"):
        assert result.noise_report.get(expected_rule, 0) >= 1

    newly_imported = set(sys.modules) - before_modules
    for mod_name in newly_imported:
        assert not any(
            mod_name == forbidden or mod_name.startswith(f"{forbidden}.")
            for forbidden in forbidden_modules
        ), f"Unexpected LLM/HTTP module imported during deterministic diff: {mod_name}"


def test_determinism() -> None:
    digests: set[str] = set()
    for _ in range(20):
        result = run_diff(load_scenario_snapshots("s1_pricing_overhaul"))
        payload = _serialize_diff(result).encode("utf-8")
        digests.add(hashlib.sha256(payload).hexdigest())
    assert len(digests) == 1
