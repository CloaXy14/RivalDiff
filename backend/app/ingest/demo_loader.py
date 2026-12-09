"""Synthetic demo scenario loader for deterministic replay and testing."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from app.ingest.extractor import ExtractionResult, extract_blocks

DEFAULT_SCENARIOS_DIR = Path(__file__).resolve().parents[3] / "demo" / "scenarios"

SCENARIO_ALIASES: dict[str, str] = {
    "s1": "s1_pricing_overhaul",
    "s2": "s2_enterprise_pivot",
    "s3": "s3_noise_only",
}


class DemoPositioning(BaseModel):
    """Fictional founder positioning context bundled with each demo scenario."""

    product_name: str
    positioning: str
    icp: str
    key_differentiator: str


class DemoSnapshotPair(BaseModel):
    """Relative HTML filenames and capture timestamps for one URL in a demo scenario."""

    t_minus_1: str
    t0: str
    t_minus_1_captured_at: str
    t0_captured_at: str


class DemoExpected(BaseModel):
    """Expected diff outcome metadata stored in scenario.json."""

    short_circuit: bool
    must_detect: list[str] = Field(default_factory=list)
    must_suppress: list[str] = Field(default_factory=list)


class DemoScenarioMeta(BaseModel):
    """Lightweight summary metadata for listing demo scenarios."""

    id: str
    title: str
    description: str = ""
    competitor_name: str
    urls: list[str]


class DemoScenario(DemoScenarioMeta):
    """Full scenario configuration loaded from scenario.json."""

    positioning: DemoPositioning
    snapshots: dict[str, DemoSnapshotPair]
    expected: DemoExpected
    replay: str | None = None


def _resolve_scenarios_dir(scenarios_dir: Path | None) -> Path:
    return (scenarios_dir or DEFAULT_SCENARIOS_DIR).resolve()


def _resolve_scenario_path(scenario_id: str, base_dir: Path) -> Path:
    cleaned = scenario_id.strip()
    if not cleaned:
        raise ValueError("scenario_id must not be empty")
    canonical = SCENARIO_ALIASES.get(cleaned.lower(), cleaned)
    if Path(canonical).name != canonical or canonical.startswith("_"):
        raise ValueError(f"Invalid scenario_id: {scenario_id!r}")
    scenario_dir = (base_dir / canonical).resolve()
    if scenario_dir.parent != base_dir:
        raise ValueError(f"Invalid scenario_id path: {scenario_id!r}")
    manifest_path = scenario_dir / "scenario.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Demo scenario not found: {scenario_id!r}")
    return scenario_dir


def list_scenarios(scenarios_dir: Path | None = None) -> list[DemoScenarioMeta]:
    """Return metadata for all available demo scenarios sorted by scenario ID."""
    base_dir = _resolve_scenarios_dir(scenarios_dir)
    if not base_dir.is_dir():
        return []
    metas: list[DemoScenarioMeta] = []
    for entry in sorted(base_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith("_"):
            continue
        manifest = entry / "scenario.json"
        if not manifest.is_file():
            continue
        metas.append(DemoScenarioMeta.model_validate_json(manifest.read_text(encoding="utf-8")))
    metas.sort(key=lambda item: item.id)
    return metas


def load_scenario(scenario_id: str, scenarios_dir: Path | None = None) -> DemoScenario:
    """Load and validate scenario.json by full ID or short alias (s1, s2, s3)."""
    base_dir = _resolve_scenarios_dir(scenarios_dir)
    scenario_dir = _resolve_scenario_path(scenario_id, base_dir)
    manifest = scenario_dir / "scenario.json"
    return DemoScenario.model_validate_json(manifest.read_text(encoding="utf-8"))


def load_scenario_snapshots(
    scenario_id: str,
    scenarios_dir: Path | None = None,
) -> list[tuple[ExtractionResult, ExtractionResult]]:
    """Extract (T-1, T0) Block snapshots for every URL in a demo scenario."""
    base_dir = _resolve_scenarios_dir(scenarios_dir)
    scenario_dir = _resolve_scenario_path(scenario_id, base_dir)
    scenario = DemoScenario.model_validate_json(
        (scenario_dir / "scenario.json").read_text(encoding="utf-8")
    )

    pairs: list[tuple[ExtractionResult, ExtractionResult]] = []
    for url in scenario.urls:
        snap = scenario.snapshots[url]
        before_html = (scenario_dir / snap.t_minus_1).read_text(encoding="utf-8")
        after_html = (scenario_dir / snap.t0).read_text(encoding="utf-8")
        pairs.append((extract_blocks(before_html, url), extract_blocks(after_html, url)))
    return pairs
