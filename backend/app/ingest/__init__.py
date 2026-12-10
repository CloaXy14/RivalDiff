"""Public snapshot ingestion, HTML block extraction, safeguards, and demo scenario loaders."""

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
from app.ingest.fetcher import FetchError, FetchFailure, FetchResult, LiveFetcher
from app.ingest.pii import (
    REDACTED_EMAIL,
    REDACTED_HANDLE,
    REDACTED_PHONE,
    PiiRedactionResult,
    scrub_extraction_result,
    scrub_text,
)
from app.ingest.robots import RobotsChecker, RobotsDecision
from app.ingest.url_guard import (
    RIVALDIFF_USER_AGENT,
    DenylistConfig,
    DnsResolver,
    HostRateLimiter,
    UrlGuardError,
    ValidatedTarget,
    canonicalize_url,
    is_public_ip,
    load_denylist,
    resolve_and_validate_url,
    validate_url_static,
)

__all__ = [
    "Block",
    "BlockKind",
    "DemoExpected",
    "DemoPositioning",
    "DemoScenario",
    "DemoScenarioMeta",
    "DemoSnapshotPair",
    "DenylistConfig",
    "DnsResolver",
    "ExtractionResult",
    "FetchError",
    "FetchFailure",
    "FetchResult",
    "HostRateLimiter",
    "LiveFetcher",
    "PiiRedactionResult",
    "REDACTED_EMAIL",
    "REDACTED_HANDLE",
    "REDACTED_PHONE",
    "RIVALDIFF_USER_AGENT",
    "RobotsChecker",
    "RobotsDecision",
    "UrlGuardError",
    "ValidatedTarget",
    "canonicalize_url",
    "extract_blocks",
    "is_public_ip",
    "list_scenarios",
    "load_denylist",
    "load_scenario",
    "load_scenario_snapshots",
    "resolve_and_validate_url",
    "scrub_extraction_result",
    "scrub_text",
    "validate_url_static",
]
