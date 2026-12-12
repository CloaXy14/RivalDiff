"""Black-box acceptance tests for Phase 5 replay, baseline, and diagram scripts."""

from __future__ import annotations

import asyncio
import importlib.util
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

from app.core.telemetry import estimate_messages_tokens, pack_chunks_for_classification
from app.diff.engine import run_diff
from app.ingest.demo_loader import load_scenario, load_scenario_snapshots
from app.llm.prompts import CLASSIFY_PROMPT_VERSION, render_classify_messages
from app.llm.providers.base import ProviderResponse, TokenUsage
from app.llm.providers.replay import ReplayProvider
from app.llm.router import extract_json_object
from app.llm.schemas import ClassificationOutput, FounderPositioning
from app.llm.verifier import verify_classification
from app.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"
RECORD_REPLAY_SCRIPT = SCRIPTS_DIR / "record_replay.py"
BASELINE_SCRIPT = SCRIPTS_DIR / "naive_token_baseline.py"
EXPORT_DIAGRAM_SCRIPT = SCRIPTS_DIR / "export_diagram.sh"


def _load_script_module(path: Path, module_name: str) -> ModuleType:
    if not path.is_file():
        pytest.fail(f"Expected script not found: {path}")
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def _build_grounded_s1_classification_json() -> tuple[str, str, list[Any]]:
    scenario = load_scenario("s1_pricing_overhaul")
    positioning = FounderPositioning.model_validate(scenario.positioning.model_dump())
    snapshot_pairs = load_scenario_snapshots("s1_pricing_overhaul")
    diff = run_diff(snapshot_pairs)
    material_chunks = [chunk for chunk in diff.chunks if chunk.material]
    base_messages, _, _ = render_classify_messages(positioning, scenario.competitor_name, [])
    base_tokens = estimate_messages_tokens(base_messages)
    included_chunks, _ = pack_chunks_for_classification(material_chunks, base_tokens)
    _, _, expected_sha256 = render_classify_messages(
        positioning,
        scenario.competitor_name,
        included_chunks,
    )

    chunk = included_chunks[0]
    payload = {
        "signals": [
            {
                "chunk_ids": [chunk.chunk_id],
                "quote_chunk_id": chunk.chunk_id,
                "change_type": "pricing_shift",
                "severity_estimate": "high",
                "headline": "Checkwise updated pricing tier structure and seat limits",
                "before_quote": chunk.before_text[:200],
                "after_quote": chunk.after_text[:200],
                "source_url": chunk.url,
                "section_label": chunk.section_label[:120],
                "reasoning": (
                    "Checkwise changed pricing terms directly affecting remote agency buyers "
                    "comparing per-seat pricing against Tallyflow's flat plan."
                ),
                "confidence_score": 0.9,
                "counter_interpretation": {
                    "why_you_might_ignore_this": (
                        "This pricing change could be an isolated packaging test targeting "
                        "smaller self-serve teams rather than established agencies."
                    ),
                    "alternative_explanation": "ab_test",
                    "evidence_that_would_confirm": (
                        "Check archived snapshots in 7 days and verify with two prospect calls."
                    ),
                },
            }
        ],
        "unclassified_chunk_ids": [c.chunk_id for c in included_chunks[1:]],
    }
    return json.dumps(payload), expected_sha256, included_chunks


class _MockAdapter:
    def __init__(self, response_text: str) -> None:
        self._response_text = response_text

    async def complete(
        self,
        messages: list[Any],
        *,
        max_tokens: int,
    ) -> ProviderResponse:
        del messages, max_tokens
        return ProviderResponse(
            text=self._response_text,
            usage=TokenUsage(
                prompt_tokens=910,
                completion_tokens=240,
                reasoning_tokens=0,
                tokens_source="provider",
            ),
            http_status=200,
            latency_ms=125,
        )


def test_record_replay_helper_writes_valid_artifact_with_mocked_adapter(tmp_path: Path) -> None:
    module = _load_script_module(RECORD_REPLAY_SCRIPT, "record_replay_under_test")
    response_json, expected_sha256, included_chunks = _build_grounded_s1_classification_json()
    output_path = tmp_path / "replay_call1.json"
    mock_adapter = _MockAdapter(response_json)

    build_fn = getattr(module, "build_classify_prompt_for_scenario", None)
    assert callable(build_fn), "record_replay.py must export build_classify_prompt_for_scenario"
    built = build_fn("s1")
    assert built is not None

    record_fn = getattr(module, "record_scenario_replay", None)
    assert callable(record_fn), "record_replay.py must export record_scenario_replay"

    sig = inspect.signature(record_fn)
    kwargs: dict[str, Any] = {}
    if "scenario_id" in sig.parameters:
        kwargs["scenario_id"] = "s1"
    if "provider_id" in sig.parameters:
        kwargs["provider_id"] = "groq_gpt_oss_120b"
    elif "provider" in sig.parameters:
        kwargs["provider"] = "groq_gpt_oss_120b"
    if "output_path" in sig.parameters:
        kwargs["output_path"] = output_path
    elif "output" in sig.parameters:
        kwargs["output"] = output_path
    if "adapter" in sig.parameters:
        kwargs["adapter"] = mock_adapter
    elif "adapter_factory" in sig.parameters:
        kwargs["adapter_factory"] = lambda *_args, **_kw: mock_adapter

    result = record_fn(**kwargs)
    if inspect.isawaitable(result):
        asyncio.run(result)

    assert output_path.is_file()
    artifact, replay_resp = ReplayProvider.load(output_path)
    assert artifact.prompt_version == CLASSIFY_PROMPT_VERSION
    assert artifact.prompt_sha256 == expected_sha256
    assert artifact.provider == "groq_gpt_oss_120b"
    assert replay_resp.usage.prompt_tokens == 910
    assert replay_resp.usage.completion_tokens == 240

    parsed = ClassificationOutput.model_validate_json(extract_json_object(replay_resp.text))
    cls_res = verify_classification(parsed, included_chunks)
    assert len(cls_res.signals) == 1
    assert cls_res.signals[0].grounded is True


def test_record_replay_http_client_mock_transport_end_to_end(tmp_path: Path) -> None:
    module = _load_script_module(RECORD_REPLAY_SCRIPT, "record_replay_http_under_test")
    response_json, expected_sha256, included_chunks = _build_grounded_s1_classification_json()
    output_path = tmp_path / "http_replay_call1.json"

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": response_json}}],
                "usage": {
                    "prompt_tokens": 880,
                    "completion_tokens": 215,
                    "completion_tokens_details": {"reasoning_tokens": 12},
                },
            },
        )

    async def _run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
            await module.record_scenario_replay(
                "s1",
                provider_id="groq_gpt_oss_120b",
                output_path=output_path,
                app_settings=Settings(groq_api_key="gsk_test_dummy_key_not_real"),
                http_client=client,
            )

    asyncio.run(_run())

    artifact, replay_resp = ReplayProvider.load(output_path)
    assert artifact.prompt_version == CLASSIFY_PROMPT_VERSION
    assert artifact.prompt_sha256 == expected_sha256
    assert replay_resp.usage.prompt_tokens == 880
    assert replay_resp.usage.completion_tokens == 215
    assert replay_resp.usage.reasoning_tokens == 12
    parsed = ClassificationOutput.model_validate_json(extract_json_object(replay_resp.text))
    cls_res = verify_classification(parsed, included_chunks)
    assert len(cls_res.signals) == 1
    assert cls_res.signals[0].grounded is True


def test_record_replay_cli_refuses_s3_and_missing_key_without_secret_leak(
    tmp_path: Path,
) -> None:
    assert RECORD_REPLAY_SCRIPT.is_file(), f"Missing {RECORD_REPLAY_SCRIPT}"

    s3_proc = subprocess.run(
        [
            sys.executable,
            str(RECORD_REPLAY_SCRIPT),
            "--scenario",
            "s3",
            "--output",
            str(tmp_path / "s3_replay.json"),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert s3_proc.returncode == 1
    assert not (tmp_path / "s3_replay.json").exists()

    sentinel_secret = "rd_test_secret_do_not_leak_98765"
    clean_env = dict(os.environ)
    clean_env["GROQ_API_KEY"] = ""
    clean_env["GEMINI_API_KEY"] = sentinel_secret
    clean_env["OPENROUTER_API_KEY"] = ""

    missing_key_proc = subprocess.run(
        [
            sys.executable,
            str(RECORD_REPLAY_SCRIPT),
            "--scenario",
            "s1",
            "--provider",
            "groq_gpt_oss_120b",
            "--output",
            str(tmp_path / "missing_key.json"),
        ],
        cwd=REPO_ROOT,
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing_key_proc.returncode == 1
    combined_output = f"{missing_key_proc.stdout}\n{missing_key_proc.stderr}"
    assert "GROQ_API_KEY" in combined_output
    assert sentinel_secret not in combined_output
    assert not (tmp_path / "missing_key.json").exists()


def test_naive_token_baseline_cli_all_json() -> None:
    assert BASELINE_SCRIPT.is_file(), f"Missing {BASELINE_SCRIPT}"

    proc = subprocess.run(
        [sys.executable, str(BASELINE_SCRIPT), "--scenario", "all", "--json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr

    parsed = json.loads(proc.stdout)
    if isinstance(parsed, dict) and "scenarios" in parsed:
        rows = parsed["scenarios"]
    elif isinstance(parsed, dict):
        rows = list(parsed.values())
    else:
        rows = parsed
    assert isinstance(rows, list)

    by_id = {row["scenario_id"]: row for row in rows}
    assert {
        "s1_pricing_overhaul",
        "s2_enterprise_pivot",
        "s3_noise_only",
    }.issubset(by_id.keys())

    s3 = by_id["s3_noise_only"]
    assert s3["short_circuit"] is True
    assert s3["diff_prompt_tokens_est"] == 0
    assert s3["saved_pct_clean"] == 1.0

    for sid in ("s1_pricing_overhaul", "s2_enterprise_pivot"):
        row = by_id[sid]
        assert row["short_circuit"] is False
        assert (
            row["naive_tokens_raw_html"]
            > row["naive_tokens_clean"]
            > row["diff_prompt_tokens_est"]
            > 0
        )


def test_export_diagram_script_check_and_mock_mmdc(tmp_path: Path) -> None:
    assert EXPORT_DIAGRAM_SCRIPT.is_file(), f"Missing {EXPORT_DIAGRAM_SCRIPT}"

    check_proc = subprocess.run(
        ["bash", str(EXPORT_DIAGRAM_SCRIPT), "--check"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_proc.returncode == 0, check_proc.stderr

    invocations_log = tmp_path / "mmdc_invocations.log"
    mock_mmdc = tmp_path / "mock_mmdc.sh"
    mock_mmdc.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f'printf "%s\\n" "$*" >> "{invocations_log}"\n'
        'out_file=""\n'
        'while [ "$#" -gt 0 ]; do\n'
        '  if [ "$1" = "-o" ]; then\n'
        '    out_file="$2"\n'
        "    shift 2\n"
        "  else\n"
        "    shift\n"
        "  fi\n"
        "done\n"
        'if [ -n "$out_file" ]; then\n'
        '  mkdir -p "$(dirname "$out_file")"\n'
        '  printf "rendered\\n" > "$out_file"\n'
        "fi\n",
        encoding="utf-8",
    )
    mock_mmdc.chmod(0o755)

    input_mmd = tmp_path / "architecture.mmd"
    input_mmd.write_text("flowchart TD\n  A[Start] --> B[End]\n", encoding="utf-8")
    out_svg = tmp_path / "out" / "architecture.svg"
    out_png = tmp_path / "out" / "architecture.png"

    env = dict(os.environ)
    env["MMDC_BIN"] = str(mock_mmdc)

    render_proc = subprocess.run(
        [
            "bash",
            str(EXPORT_DIAGRAM_SCRIPT),
            str(input_mmd),
            str(out_svg),
            str(out_png),
        ],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert render_proc.returncode == 0, render_proc.stderr
    assert out_svg.is_file()
    assert out_png.is_file()

    calls = invocations_log.read_text(encoding="utf-8").splitlines()
    assert len(calls) == 2
    assert f"-i {input_mmd} -o {out_svg}" in calls[0]
    assert f"-i {input_mmd} -o {out_png}" in calls[1]
    assert "-b white" in calls[1]
    assert "--size 2400" in calls[1]

    missing_proc = subprocess.run(
        [
            "bash",
            str(EXPORT_DIAGRAM_SCRIPT),
            str(tmp_path / "does_not_exist.mmd"),
            str(out_svg),
            str(out_png),
        ],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing_proc.returncode != 0


def test_container_build_dockerfiles_and_dockerignore_regressions() -> None:
    backend_dockerfile = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "uv sync --frozen --no-dev --no-install-project" in backend_dockerfile
    assert "uv sync --frozen --no-dev --no-editable" in backend_dockerfile
    assert "--offline" not in backend_dockerfile

    frontend_dockerignore_path = REPO_ROOT / "frontend" / ".dockerignore"
    assert frontend_dockerignore_path.is_file(), (
        "frontend/.dockerignore must exist when docker-compose builds with context ./frontend"
    )
    ignore_entries = {
        line.strip().rstrip("/")
        for line in frontend_dockerignore_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert "node_modules" in ignore_entries
    assert "dist" in ignore_entries

    frontend_dockerfile = (REPO_ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY . ." not in frontend_dockerfile
    assert "src" in frontend_dockerfile
