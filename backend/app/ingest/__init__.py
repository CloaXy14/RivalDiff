"""Public snapshot ingestion, HTML block extraction, and demo scenario loaders."""

from app.ingest.demo_loader import (
    DemoExpected,
    DemoPositioning,
    DemoScenario,
    DemoScenarioMeta,
    DemoSnapshotPair,
    list_scenarios,
    load_scenario,
    load_scenario_snapshots,
)
from app.ingest.extractor import Block, BlockKind, ExtractionResult, extract_blocks

__all__ = [
    "Block",
    "BlockKind",
    "DemoExpected",
    "DemoPositioning",
    "DemoScenario",
    "DemoScenarioMeta",
    "DemoSnapshotPair",
    "ExtractionResult",
    "extract_blocks",
    "list_scenarios",
    "load_scenario",
    "load_scenario_snapshots",
]
