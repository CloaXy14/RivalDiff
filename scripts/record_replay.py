#!/usr/bin/env python3
"""Record a real free-tier Call 1 replay artifact into demo/scenarios/<id>/replay_call1.json."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.telemetry import (  # noqa: E402
    CALL1_MAX_OUTPUT_TOKENS,
    estimate_messages_tokens,
    pack_chunks_for_classification,
)
from app.diff.engine import DiffChunk, run_diff  # noqa: E402
from app.ingest.demo_loader import (  # noqa: E402
    DEFAULT_SCENARIOS_DIR,
    DemoScenario,
    load_scenario,
    load_scenario_snapshots,
)
from app.llm.prompts import render_classify_messages  # noqa: E402
from app.llm.providers.base import LLMProviderAdapter, ProviderError  # noqa: E402
from app.llm.providers.gemini import GeminiAdapter  # noqa: E402
from app.llm.providers.openai_compat import OpenAICompatAdapter  # noqa: E402
from app.llm.providers.replay import ReplayArtifact, ReplayUsage  # noqa: E402
from app.llm.registry import (  # noqa: E402
    ProviderConfig,
    ResolvedProvider,
    load_registry,
    resolve_chain,
)
from app.llm.router import extract_json_object  # noqa: E402
from app.llm.schemas import (  # noqa: E402
    ChatMessage,
    ClassificationOutput,
    ClassificationResult,
    FounderPositioning,
)
from app.llm.verifier import verify_classification  # noqa: E402
from app.settings import Settings  # noqa: E402
from app.settings import settings as default_settings  # noqa: E402

DEFAULT_SCENARIO_ID = "s1"
DEFAULT_PROVIDER_ID = "groq_gpt_oss_120b"


class MissingProviderCredentialError(RuntimeError):
    """Raised when the selected free-tier provider has no configured API key."""


@dataclass(frozen=True)
class ClassifyPromptBundle:
    """Deterministic Call 1 prompt payload and metadata for a non-short-circuit scenario."""

    scenario: DemoScenario
    included_chunks: list[DiffChunk]
    messages: list[ChatMessage]
    prompt_version: str
    prompt_sha256: str


def default_replay_output_path(
    scenario: DemoScenario,
    *,
    scenarios_dir: Path | None = None,
) -> Path:
    """Resolve the default replay_call1.json destination for a scenario."""
    base_dir = (scenarios_dir or DEFAULT_SCENARIOS_DIR).resolve()
    replay_filename = scenario.replay or "replay_call1.json"
    return (base_dir / scenario.id / replay_filename).resolve()


def build_classify_prompt_for_scenario(
    scenario_id: str,
    *,
    scenarios_dir: Path | None = None,
) -> ClassifyPromptBundle:
    """Run deterministic diff + chunk packing + prompt rendering identically to orchestrator.py."""
    scenario = load_scenario(scenario_id, scenarios_dir=scenarios_dir)
    if scenario.expected.short_circuit:
        raise ValueError(
            f"Scenario {scenario.id!r} is a short-circuit scenario (no Call 1 LLM replay needed)."
        )

    snapshot_pairs = load_scenario_snapshots(scenario.id, scenarios_dir=scenarios_dir)
    diff = run_diff(snapshot_pairs)
    material_chunks = [chunk for chunk in diff.chunks if chunk.material]
    if diff.short_circuit or not material_chunks:
        raise ValueError(
            f"Scenario {scenario.id!r} produced no material diff chunks (short-circuit)."
        )

    positioning = FounderPositioning.model_validate(scenario.positioning.model_dump())
    base_messages, _, _ = render_classify_messages(positioning, scenario.competitor_name, [])
    base_tokens = estimate_messages_tokens(base_messages)
    included_chunks, _ = pack_chunks_for_classification(material_chunks, base_tokens)
    messages, prompt_version, prompt_sha256 = render_classify_messages(
        positioning,
        scenario.competitor_name,
        included_chunks,
    )
    return ClassifyPromptBundle(
        scenario=scenario,
        included_chunks=included_chunks,
        messages=messages,
        prompt_version=prompt_version,
        prompt_sha256=prompt_sha256,
    )


def resolve_replay_provider(
    provider_id: str,
    *,
    app_settings: Settings | None = None,
) -> tuple[ProviderConfig, ResolvedProvider]:
    """Validate and resolve a non-self-host free-tier provider from llm_providers.yaml."""
    active_settings = app_settings or default_settings
    registry = load_registry(app_settings=active_settings)
    provider_map = registry.provider_map()
    if provider_id not in provider_map:
        allowed = ", ".join(p.id for p in registry.providers if not p.self_host_only)
        raise ValueError(f"Unknown provider {provider_id!r}. Available non-self-host: {allowed}")

    cfg = provider_map[provider_id]
    if cfg.self_host_only:
        raise ValueError(
            f"Provider {provider_id!r} is self_host_only and cannot be used for replay recording."
        )

    chain = resolve_chain(registry, "classify", app_settings=active_settings)
    for entry in chain:
        if entry.id == provider_id:
            return cfg, entry

    raise ValueError(f"Provider {provider_id!r} is not configured in the 'classify' router chain.")


def _build_adapter(
    provider: ResolvedProvider,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> LLMProviderAdapter:
    if provider.kind == "gemini":
        return GeminiAdapter(provider, client=http_client)
    return OpenAICompatAdapter(provider, client=http_client)


async def record_scenario_replay(
    scenario_id: str,
    *,
    provider_id: str = DEFAULT_PROVIDER_ID,
    output_path: Path | None = None,
    scenarios_dir: Path | None = None,
    app_settings: Settings | None = None,
    adapter: LLMProviderAdapter | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[ReplayArtifact, ClassificationResult, Path]:
    """Run Call 1, validate ClassificationOutput + verifier grounding, and write ReplayArtifact."""
    bundle = build_classify_prompt_for_scenario(scenario_id, scenarios_dir=scenarios_dir)
    cfg, resolved = resolve_replay_provider(provider_id, app_settings=app_settings)

    active_adapter = adapter
    if active_adapter is None:
        if not resolved.available():
            env_hint = cfg.key_env or "provider API key"
            raise MissingProviderCredentialError(
                f"Missing API key for provider {resolved.id!r} ({env_hint}). "
                f"Human-only action required: export {env_hint} in your shell or .env, "
                f"then re-run scripts/record_replay.py --scenario {scenario_id} "
                f"--provider {resolved.id}."
            )
        active_adapter = _build_adapter(resolved, http_client=http_client)

    response = await active_adapter.complete(
        bundle.messages,
        max_tokens=CALL1_MAX_OUTPUT_TOKENS,
    )

    raw_json = extract_json_object(response.text)
    parsed = ClassificationOutput.model_validate_json(raw_json)
    verification = verify_classification(parsed, bundle.included_chunks)

    artifact = ReplayArtifact(
        recorded_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        provider=resolved.id,
        model=resolved.model,
        prompt_version=bundle.prompt_version,
        prompt_sha256=bundle.prompt_sha256,
        usage=ReplayUsage(
            prompt_tokens=response.usage.prompt_tokens,
            completion_tokens=response.usage.completion_tokens,
            reasoning_tokens=response.usage.reasoning_tokens,
        ),
        raw_response_text=response.text,
    )

    target_path = (
        output_path.resolve()
        if output_path is not None
        else default_replay_output_path(bundle.scenario, scenarios_dir=scenarios_dir)
    )
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(artifact.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return artifact, verification, target_path


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Record a frozen Call 1 replay artifact for a non-short-circuit demo scenario."
        )
    )
    parser.add_argument(
        "--scenario",
        default=DEFAULT_SCENARIO_ID,
        help="Scenario ID or alias (e.g. s1, s2). Short-circuit scenarios like s3 are rejected.",
    )
    parser.add_argument(
        "--provider",
        default=DEFAULT_PROVIDER_ID,
        help="Non-self-host free-tier provider ID from llm_providers.yaml.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output path overriding demo/scenarios/<id>/replay_call1.json.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning 0 on valid replay capture and 1 on error."""
    args = _parse_args(argv)
    try:
        artifact, verification, target_path = asyncio.run(
            record_scenario_replay(
                args.scenario,
                provider_id=args.provider,
                output_path=args.output,
            )
        )
    except MissingProviderCredentialError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (ValueError, FileNotFoundError, ProviderError, ValidationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    grounded_count = sum(1 for sig in verification.signals if sig.grounded)
    print(
        f"Recorded {target_path} | provider={artifact.provider} | model={artifact.model} | "
        f"prompt={artifact.prompt_version}:{artifact.prompt_sha256[:12]} | "
        f"signals={len(verification.signals)} (grounded={grounded_count}) | "
        f"tokens={artifact.usage.prompt_tokens}+{artifact.usage.completion_tokens}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
