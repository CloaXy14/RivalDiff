#!/usr/bin/env python3
"""Measure real token/call telemetry for the AI Disclosure (blueprint §8.5).

Drives a running RivalDiff backend through its public API exactly as a founder would:
demo scenario (live free-tier LLM, chaos off) -> canonical gate decisions -> submit ->
synthesize. Writes every LLM attempt to a raw CSV, then aggregates it into
docs/benchmark/token_stats.csv and docs/ai-disclosure.generated.md. Nothing is typed by hand:
re-running `aggregate()` on the raw CSV reproduces both outputs.

Usage (backend must be running, e.g. `docker compose up` or the Render URL):
    python scripts/measure_runs.py --scenarios s1 s2 s3 --repeats 5 --stances canonical
"""

from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_CSV = REPO_ROOT / "docs" / "benchmark" / "token_runs.csv"
DEFAULT_STATS_CSV = REPO_ROOT / "docs" / "benchmark" / "token_stats.csv"
DEFAULT_MD = REPO_ROOT / "docs" / "ai-disclosure.generated.md"

ACTIVE_STATES = {"CREATED", "INGESTING", "DIFFING", "CLASSIFYING", "SYNTHESIZING"}

# Canonical decision paths. S1 follows the demo path in blueprint §7.4. S2 follows §7.5's
# intended outcome (Counter-Position on the move upmarket). S3 short-circuits (no signals).
# Rationales are founder-voice, specific (anti-generic check) and not copied from the AI text.
CANONICAL: dict[str, dict[str, tuple[str, str | None, str]]] = {
    "s1": {
        "feature_claim": (
            "material_threat",
            "double_down",
            "Their AI reports are beta and per-seat; ours are production-ready and flat-priced, "
            "which is what agency ops leads budget for.",
        ),
        "pricing_shift": (
            "material_threat",
            "counter_position",
            "Per-seat increases make our flat €49 agency plan cheaper for any team above "
            "six people.",
        ),
        "packaging_change": (
            "ignore_noise",
            None,
            "Free-tier changes target 3-person teams, not our 10 to 50 person agency ICP.",
        ),
        "icp_pivot": (
            "needs_more_evidence",
            None,
            "SSO and a sales CTA alone do not prove an enterprise pivot; watch next week's pages.",
        ),
    },
    "s2": {
        "icp_pivot": (
            "material_threat",
            "counter_position",
            "Cadenza just left 10 to 50 person agencies behind; we stay free to start and "
            "sales-free.",
        ),
        "packaging_change": (
            "material_threat",
            "counter_position",
            "Removing the free plan and adding a 10-seat minimum pushes small agencies toward us.",
        ),
        "messaging_reframe": (
            "material_threat",
            "counter_position",
            "Dropping 'no sales calls' leaves our self-serve, no-demo onboarding as a clear "
            "contrast.",
        ),
        "pricing_shift": (
            "needs_more_evidence",
            None,
            "The €9 annual price matters only if agencies compare per-seat cost; check "
            "win-loss notes.",
        ),
        "feature_claim": (
            "ignore_noise",
            None,
            "SOC 2 and SCIM rarely decide purchases for 10 to 50 person agencies in our pipeline.",
        ),
    },
}
DEFAULT_DECISION = (
    "needs_more_evidence",
    None,
    "Not part of the canonical path for this scenario; parked until more evidence arrives.",
)
GUT_FOR_VERDICT = {
    "material_threat": "threat",
    "ignore_noise": "noise",
    "needs_more_evidence": "unsure",
}

RAW_FIELDS = [
    "measured_at",
    "git_sha",
    "scenario",
    "repeat",
    "run_id",
    "final_state",
    "drafts_generator",
    "naive_tokens_clean",
    "naive_tokens_raw_html",
    "diff_prompt_tokens_est",
    "saved_pct_clean",
    "saved_pct_raw",
    "call_no",
    "attempt",
    "provider",
    "model",
    "status",
    "http_status",
    "latency_ms",
    "prompt_tokens",
    "completion_tokens",
    "reasoning_tokens",
    "tokens_source",
    "replayed",
    "fallback_reason",
]
STATS_FIELDS = [
    "scenario",
    "call",
    "n",
    "prompt_median",
    "prompt_p90",
    "completion_median",
    "completion_p90",
    "reasoning_median",
    "reasoning_p90",
    "attempts_median",
    "fallback_rate",
    "latency_ms_median",
    "calls_per_run_mean",
    "saved_clean_median",
    "saved_raw_median",
]


def scenario_key(scenario: str) -> str:
    """Normalize 's1' or 's1_pricing_overhaul' to 's1'."""
    return scenario.split("_", 1)[0].lower()


def canonical_decision(scenario: str, signal: dict[str, Any]) -> dict[str, Any]:
    """Build the SignalDecisionIn payload for one signal on the canonical path."""
    llm = signal.get("llm") or {}
    change_type = str(llm.get("change_type", ""))
    verdict, stance, rationale = CANONICAL.get(scenario_key(scenario), {}).get(
        change_type, DEFAULT_DECISION
    )
    # An unverified quote cannot be a Material Threat without a human check; the harness
    # never ticks that box on a human's behalf, so it parks the signal instead.
    if verdict == "material_threat" and not signal.get("grounded", False):
        verdict, stance = "needs_more_evidence", None
    # No human dwell time exists in an automated run; these runs never feed cognitive metrics.
    payload: dict[str, Any] = {"verdict": verdict, "rationale": rationale, "time_on_signal_ms": 0}
    if stance is not None:
        payload["stance"] = stance
    return payload


def percentile(values: Sequence[float], pct: float) -> float:
    """Nearest-rank percentile (pct in 0..100); 0.0 for an empty sequence."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return float(ordered[rank - 1])


def _median(values: Sequence[float]) -> float:
    return float(statistics.median(values)) if values else 0.0


def _int(row: dict[str, str], key: str) -> int:
    value = row.get(key, "")
    return int(float(value)) if value not in ("", None) else 0


def aggregate(raw_rows: Sequence[dict[str, str]]) -> list[dict[str, Any]]:
    """Aggregate raw attempt rows into per-scenario call-level and run-level statistics.

    Replayed attempts are excluded from token figures (recorded, not spent this run).
    A call counts as a fallback if it needed more than one attempt or never succeeded live.
    """
    runs: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in raw_rows:
        runs[(row["scenario"], row["run_id"])].append(row)

    by_scenario_call: dict[tuple[str, str], list[dict[str, float]]] = defaultdict(list)
    by_scenario_run: dict[str, list[dict[str, float]]] = defaultdict(list)

    for (scenario, _run_id), rows in runs.items():
        first = rows[0]
        attempts = [r for r in rows if r.get("call_no")]
        calls: dict[str, list[dict[str, str]]] = defaultdict(list)
        for r in attempts:
            calls[r["call_no"]].append(r)

        run_tokens = {"prompt": 0.0, "completion": 0.0, "reasoning": 0.0, "latency": 0.0}
        any_fallback = False
        for call_no, call_rows in calls.items():
            live = [r for r in call_rows if r.get("replayed", "").lower() != "true"]
            fallback = len(call_rows) > 1 or not any(r.get("status") == "ok" for r in live)
            any_fallback = any_fallback or fallback
            stats = {
                "prompt": float(sum(_int(r, "prompt_tokens") for r in live)),
                "completion": float(sum(_int(r, "completion_tokens") for r in live)),
                "reasoning": float(sum(_int(r, "reasoning_tokens") for r in live)),
                "latency": float(sum(_int(r, "latency_ms") for r in call_rows)),
                "attempts": float(len(call_rows)),
                "fallback": 1.0 if fallback else 0.0,
            }
            by_scenario_call[(scenario, call_no)].append(stats)
            for key in run_tokens:
                run_tokens[key] += stats[key]

        by_scenario_run[scenario].append(
            {
                **run_tokens,
                "attempts": float(len(attempts)),
                "fallback": 1.0 if any_fallback else 0.0,
                "calls": float(len(calls)),
                # The API reports savings as fractions (0.81 = 81%).
                "saved_clean": 100 * float(first.get("saved_pct_clean") or 0.0),
                "saved_raw": 100 * float(first.get("saved_pct_raw") or 0.0),
            }
        )

    def _row(scenario: str, call: str, items: list[dict[str, float]]) -> dict[str, Any]:
        def col(key: str) -> list[float]:
            return [item[key] for item in items]

        row: dict[str, Any] = {
            "scenario": scenario,
            "call": call,
            "n": len(items),
            "prompt_median": _median(col("prompt")),
            "prompt_p90": percentile(col("prompt"), 90),
            "completion_median": _median(col("completion")),
            "completion_p90": percentile(col("completion"), 90),
            "reasoning_median": _median(col("reasoning")),
            "reasoning_p90": percentile(col("reasoning"), 90),
            "attempts_median": _median(col("attempts")),
            "fallback_rate": round(statistics.fmean(col("fallback")), 3) if items else 0.0,
            "latency_ms_median": _median(col("latency")),
            "calls_per_run_mean": "",
            "saved_clean_median": "",
            "saved_raw_median": "",
        }
        if call == "run":
            row["calls_per_run_mean"] = round(statistics.fmean(col("calls")), 2)
            row["saved_clean_median"] = round(_median(col("saved_clean")), 1)
            row["saved_raw_median"] = round(_median(col("saved_raw")), 1)
        return row

    out: list[dict[str, Any]] = []
    for scenario in sorted(by_scenario_run):
        for call_no in sorted(c for s, c in by_scenario_call if s == scenario):
            out.append(_row(scenario, f"call{call_no}", by_scenario_call[(scenario, call_no)]))
        out.append(_row(scenario, "run", by_scenario_run[scenario]))
    return out


def render_markdown(
    stats: Sequence[dict[str, Any]],
    raw_rows: Sequence[dict[str, str]],
    *,
    measured_at: str,
    base_url: str,
    git_sha: str,
) -> str:
    """Render docs/ai-disclosure.generated.md from aggregated stats."""
    providers = sorted(
        {
            f"{r['provider']} / {r['model']}"
            for r in raw_rows
            if r.get("provider") and r.get("replayed", "").lower() != "true"
        }
    )
    replayed = sum(1 for r in raw_rows if r.get("replayed", "").lower() == "true")
    template_runs = len(
        {r["run_id"] for r in raw_rows if r.get("drafts_generator") == "template_fallback"}
    )
    lines = [
        "# AI Disclosure: measured token usage (generated)",
        "",
        f"Generated by `scripts/measure_runs.py` on {measured_at} against `{base_url}` "
        f"(backend `GIT_SHA` = `{git_sha or 'unset'}`). Do not edit by hand: re-run the script, "
        "or re-aggregate `docs/benchmark/token_runs.csv`.",
        "",
        "Method: each demo scenario runs live on free-tier providers with chaos off and the "
        "canonical gate decisions (blueprint §7.4/§7.5). Token counts are provider-reported; "
        "replayed attempts are excluded. Latency is the sum over attempts of a call.",
        "",
        f"Providers that served live attempts: {', '.join(providers) or 'none'}.",
        f"Replayed attempts excluded: {replayed}. Runs whose drafts came from the 0-token "
        f"template fallback: {template_runs}.",
        "",
        "| Scenario | Call | n | Prompt tok (median / p90) | Completion tok (median / p90) | "
        "Reasoning tok (median / p90) | Attempts (median) | Fallback rate | Latency ms (median) "
        "| Calls/run (mean) | Saved vs clean / raw HTML (median %) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in stats:
        saved = f"{s['saved_clean_median']} / {s['saved_raw_median']}" if s["call"] == "run" else ""
        lines.append(
            f"| {s['scenario']} | {s['call']} | {s['n']} | "
            f"{s['prompt_median']:.0f} / {s['prompt_p90']:.0f} | "
            f"{s['completion_median']:.0f} / {s['completion_p90']:.0f} | "
            f"{s['reasoning_median']:.0f} / {s['reasoning_p90']:.0f} | "
            f"{s['attempts_median']:.0f} | {s['fallback_rate']} | {s['latency_ms_median']:.0f} | "
            f"{s['calls_per_run_mean']} | {saved} |"
        )
    lines += [
        "",
        "Honesty note (blueprint §8.3): on single, small pages the fixed prompt overhead "
        "dominates, so savings vs clean text are modest. The large savings come from no-change "
        "weeks (100%), from raw-HTML baselines, and from multi-page monitoring where unchanged "
        "pages contribute 0 tokens. Runtime cost of every run: €0.00 (free tiers only, enforced "
        "by `test_free_only_policy.py`).",
        "",
    ]
    return "\n".join(lines)


def _wait_for_state(
    client: httpx.Client, run_id: str, timeout_s: float, sleep: Callable[[float], None]
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while True:
        run: dict[str, Any] = client.get(f"/api/runs/{run_id}").raise_for_status().json()
        if run["state"] not in ACTIVE_STATES or time.monotonic() > deadline:
            return run
        sleep(1.0)


def measure_one(
    client: httpx.Client,
    scenario: str,
    *,
    timeout_s: float = 180.0,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run one scenario end to end through the API and return the final run payload."""
    created = client.post("/api/runs", json={"mode": "demo", "scenario_id": scenario})
    created.raise_for_status()
    body = created.json()
    run_id = str(body.get("id") or body.get("run_id"))
    run = _wait_for_state(client, run_id, timeout_s, sleep)

    if run["state"] == "AWAITING_HUMAN_REVIEW":
        for signal in run.get("signals", []):
            payload = canonical_decision(scenario, signal)
            sid = signal["signal_id"]
            client.put(
                f"/api/runs/{run_id}/signals/{sid}/gut",
                json={"gut_verdict": GUT_FOR_VERDICT[payload["verdict"]]},
            ).raise_for_status()
            client.put(
                f"/api/runs/{run_id}/signals/{sid}/decision", json=payload
            ).raise_for_status()
        client.post(f"/api/runs/{run_id}/decisions/submit").raise_for_status()
        client.post(f"/api/runs/{run_id}/synthesize").raise_for_status()
        run = _wait_for_state(client, run_id, timeout_s, sleep)
    return run


def raw_rows_for_run(
    run: dict[str, Any], *, scenario: str, repeat: int, measured_at: str, git_sha: str = ""
) -> list[dict[str, Any]]:
    """Flatten one run payload into raw CSV rows (one per LLM attempt; one row if none)."""
    frug = run.get("frugality") or {}
    generators = sorted({str(d.get("generator", "")) for d in run.get("drafts", [])})
    base = {
        "measured_at": measured_at,
        "git_sha": git_sha,
        "scenario": scenario_key(scenario),
        "repeat": repeat,
        "run_id": run.get("id") or run.get("run_id", ""),
        "final_state": run.get("state", ""),
        "drafts_generator": "+".join(g for g in generators if g),
        "naive_tokens_clean": frug.get("naive_tokens_clean", 0),
        "naive_tokens_raw_html": frug.get("naive_tokens_raw_html", 0),
        "diff_prompt_tokens_est": frug.get("diff_prompt_tokens_est", 0),
        "saved_pct_clean": frug.get("saved_pct_clean", 0.0),
        "saved_pct_raw": frug.get("saved_pct_raw", 0.0),
    }
    calls = run.get("llm_calls") or []
    if not calls:
        return [{**base, **{k: "" for k in RAW_FIELDS if k not in base}}]
    rows = []
    for call in calls:
        row = dict(base)
        for key in RAW_FIELDS:
            if key not in row:
                value = call.get(key, "")
                row[key] = "" if value is None else value
        rows.append(row)
    return rows


def _write_csv(path: Path, fields: Sequence[str], rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(fields))
        writer.writeheader()
        writer.writerows(rows)


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--scenarios", nargs="+", default=["s1", "s2", "s3"])
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--stances", choices=["canonical"], default="canonical")
    p.add_argument(
        "--delay", type=float, default=10.0, help="Seconds between runs (free-tier RPM)."
    )
    p.add_argument("--raw-csv", type=Path, default=DEFAULT_RAW_CSV)
    p.add_argument("--stats-csv", type=Path, default=DEFAULT_STATS_CSV)
    p.add_argument("--md", type=Path, default=DEFAULT_MD)
    p.add_argument(
        "--from-raw",
        action="store_true",
        help="Skip measuring; re-aggregate an existing --raw-csv into the stats CSV and markdown.",
    )
    return p.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    measured_at = datetime.now(UTC).strftime("%Y-%m-%d")
    git_sha = ""

    if args.from_raw:
        with args.raw_csv.open(encoding="utf-8") as fh:
            raw_rows: list[dict[str, Any]] = list(csv.DictReader(fh))
        if raw_rows:
            measured_at = str(raw_rows[0].get("measured_at", measured_at))
            git_sha = str(raw_rows[0].get("git_sha", ""))
    else:
        raw_rows = []
        with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=120) as client:
            health = client.get("/healthz").raise_for_status().json()
            git_sha = str(health.get("git_sha", ""))
            ready = client.get("/readyz").raise_for_status().json()
            live = [p["id"] for p in ready.get("providers", []) if p.get("available")]
            if not live:
                print(
                    "ERROR: /readyz reports no available provider; set a free key.", file=sys.stderr
                )
                return 1
            print(
                f"Measuring against {args.base_url} (GIT_SHA={git_sha or 'unset'}); "
                f"providers: {live}"
            )
            first = True
            for scenario in args.scenarios:
                for repeat in range(1, args.repeats + 1):
                    if not first:
                        time.sleep(args.delay)
                    first = False
                    run = measure_one(client, scenario)
                    rows = raw_rows_for_run(
                        run,
                        scenario=scenario,
                        repeat=repeat,
                        measured_at=measured_at,
                        git_sha=git_sha,
                    )
                    raw_rows.extend(rows)
                    print(
                        f"  {scenario} #{repeat}: {run['state']} | "
                        f"attempts={len(run.get('llm_calls') or [])}"
                    )
        _write_csv(args.raw_csv, RAW_FIELDS, raw_rows)

    if not raw_rows:
        print("ERROR: no measured rows to aggregate.", file=sys.stderr)
        return 1
    stats = aggregate([{k: str(v) for k, v in r.items()} for r in raw_rows])
    _write_csv(args.stats_csv, STATS_FIELDS, stats)
    args.md.parent.mkdir(parents=True, exist_ok=True)
    args.md.write_text(
        render_markdown(
            stats,
            [{k: str(v) for k, v in r.items()} for r in raw_rows],
            measured_at=measured_at,
            base_url=args.base_url,
            git_sha=git_sha,
        ),
        encoding="utf-8",
    )
    print(f"Wrote {args.raw_csv}, {args.stats_csv}, {args.md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
