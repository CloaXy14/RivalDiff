import { useState } from "react";
import { useMatch } from "react-router-dom";
import { useRunQuery } from "../lib/api";
import {
  formatDurationMs,
  formatEur,
  formatNumber,
  formatPercent,
  formatTokens,
} from "../lib/format";
import type { LLMCall } from "../lib/schemas";

function BoltIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className="shrink-0 text-teal-700"
    >
      <path
        d="M13 2L4 14h7l-1 8 9-12h-7l1-8z"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function sumCallTokens(calls: readonly LLMCall[]) {
  return calls.reduce(
    (acc, call) => ({
      prompt: acc.prompt + call.prompt_tokens,
      completion: acc.completion + call.completion_tokens,
      reasoning: acc.reasoning + call.reasoning_tokens,
    }),
    { prompt: 0, completion: 0, reasoning: 0 },
  );
}

function formatFallbackPath(calls: readonly LLMCall[]): string {
  if (calls.length === 0) {
    return "—";
  }
  return calls
    .map((call) => {
      const marker = call.status === "ok" ? "✓" : `✕ ${call.status}`;
      return `${call.provider} ${marker}`;
    })
    .join(" → ");
}

export function FrugalityMeter() {
  const match = useMatch("/run/:id/*");
  const runId = match?.params.id;
  const { data: run } = useRunQuery(runId);
  const [expanded, setExpanded] = useState(false);

  let pillLabel = "0 calls · 0 tokens · €0.00";
  let ariaSummary = "Frugality Meter: 0 calls, 0 tokens, €0.00";

  const calls = run?.llm_calls ?? [];
  const liveOkCalls = calls.filter((c) => !c.replayed && c.status === "ok");
  const replayCalls = calls.filter((c) => c.replayed);
  const nonReplayCalls = calls.filter((c) => !c.replayed);

  const isShortCircuit = Boolean(
    run && (run.diff.short_circuit || run.state === "NO_MATERIAL_CHANGE"),
  );
  const isReplayOnly = Boolean(
    run && replayCalls.length > 0 && liveOkCalls.length === 0 && nonReplayCalls.length === 0,
  );
  const hasEstimated = nonReplayCalls.some((c) => c.tokens_source === "estimated");

  const tokenTotals = sumCallTokens(calls);
  const totalTokens =
    tokenTotals.prompt + tokenTotals.completion + tokenTotals.reasoning;

  if (run) {
    if (isShortCircuit) {
      pillLabel = `0 calls · 0 tokens · 100% saved · ${formatEur(run.telemetry.cost_eur)}`;
      ariaSummary = `Frugality Meter: 0 calls, 0 tokens, 100% saved, ${formatEur(run.telemetry.cost_eur)}`;
    } else if (isReplayOnly) {
      pillLabel = `0 calls (replay) · ${formatTokens(totalTokens)} tokens recorded · ${formatEur(run.telemetry.cost_eur)}`;
      ariaSummary = `Frugality Meter: 0 calls (replay), ${formatTokens(totalTokens)} tokens recorded, ${formatEur(run.telemetry.cost_eur)}`;
    } else {
      const callCount = run.telemetry.successful_calls;
      const callWord = callCount === 1 ? "call" : "calls";
      pillLabel = `${callCount} ${callWord} · ${formatTokens(totalTokens, hasEstimated)} tokens · ${formatPercent(run.frugality.saved_pct_clean)} saved · ${formatEur(run.telemetry.cost_eur)}`;
      ariaSummary = `Frugality Meter: ${callCount} ${callWord}, ${formatTokens(totalTokens, hasEstimated)} tokens, ${formatPercent(run.frugality.saved_pct_clean)} saved, ${formatEur(run.telemetry.cost_eur)}`;
    }
  }

  const lastOkCall = [...calls].reverse().find((c) => c.status === "ok");
  const failedAttempts = calls.filter((c) => c.status !== "ok").length;

  const tokenSourceNote = isReplayOnly
    ? "recorded"
    : hasEstimated
      ? "est."
      : calls.length > 0
        ? "provider"
        : "—";

  const inPrefix = hasEstimated ? "~" : "";

  return (
    <div className="relative">
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls="frugality-meter-panel"
        aria-label={ariaSummary}
        onClick={() => setExpanded((prev) => !prev)}
        className="tabular-nums inline-flex items-center gap-1.5 rounded-full border border-teal-200 bg-teal-50 px-3 py-1.5 text-xs font-medium text-teal-900 transition-colors hover:bg-teal-100"
      >
        <BoltIcon />
        <span>{pillLabel}</span>
      </button>

      {expanded && (
        <section
          id="frugality-meter-panel"
          aria-label="Frugality Meter breakdown"
          className="absolute right-0 z-30 mt-2 w-80 max-w-[calc(100vw-2rem)] rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-800 shadow-lg sm:w-96"
        >
          <div className="flex items-center justify-between border-b border-slate-200 pb-2">
            <h2 className="font-semibold text-slate-900">Frugality Meter</h2>
            <button
              type="button"
              onClick={() => setExpanded(false)}
              className="rounded px-1.5 py-0.5 text-[11px] font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
            >
              Close
            </button>
          </div>

          <dl className="mt-3 space-y-2">
            <div className="flex justify-between gap-3">
              <dt className="text-slate-600">LLM calls this run</dt>
              <dd className="tabular-nums font-medium text-slate-900">
                {!run
                  ? "0 of max 2"
                  : isReplayOnly
                    ? "0 (replay)"
                    : `${run.telemetry.successful_calls} of max 2`}
              </dd>
            </div>

            <div className="flex justify-between gap-3">
              <dt className="text-slate-600">Attempts</dt>
              <dd className="tabular-nums font-medium text-slate-900">
                {!run
                  ? "0"
                  : failedAttempts > 0
                    ? `${run.telemetry.total_attempts} (${failedAttempts} fallback/retry)`
                    : `${run.telemetry.total_attempts}`}
              </dd>
            </div>

            <div className="flex justify-between gap-3">
              <dt className="text-slate-600">Input / output tokens</dt>
              <dd className="tabular-nums font-medium text-slate-900">
                {`${inPrefix}${formatNumber(tokenTotals.prompt)} / ${inPrefix}${formatNumber(tokenTotals.completion)} (${tokenSourceNote})`}
              </dd>
            </div>

            <div className="flex justify-between gap-3">
              <dt className="text-slate-600">Reasoning tokens</dt>
              <dd className="tabular-nums font-medium text-slate-900">
                {formatNumber(tokenTotals.reasoning)}
              </dd>
            </div>

            <div className="flex justify-between gap-3">
              <dt className="text-slate-600">Naive full-page prompt</dt>
              <dd className="tabular-nums font-medium text-slate-900">
                {run
                  ? `${formatNumber(run.frugality.naive_tokens_clean)} (est.)`
                  : "0 (est.)"}
              </dd>
            </div>

            <div className="flex justify-between gap-3">
              <dt className="text-slate-600">Diff-only prompt</dt>
              <dd className="tabular-nums font-medium text-slate-900">
                {run
                  ? `${formatNumber(run.frugality.diff_prompt_tokens_est)} (est.)`
                  : "0 (est.)"}
              </dd>
            </div>

            <div className="flex justify-between gap-3">
              <dt className="text-slate-600">Saved by diffing</dt>
              <dd className="tabular-nums text-right font-medium text-teal-900">
                {run
                  ? `${formatPercent(run.frugality.saved_pct_clean)} clean · ${formatPercent(run.frugality.saved_pct_raw)} raw HTML`
                  : "0% clean · 0% raw HTML"}
              </dd>
            </div>

            <div className="flex justify-between gap-3">
              <dt className="text-slate-600">Active provider / model</dt>
              <dd className="truncate text-right font-mono text-[11px] font-medium text-slate-900">
                {lastOkCall
                  ? `${lastOkCall.provider} · ${lastOkCall.model}`
                  : "none"}
              </dd>
            </div>

            <div className="flex justify-between gap-3">
              <dt className="text-slate-600">Fallback path</dt>
              <dd className="text-right font-mono text-[11px] font-medium text-slate-800">
                {formatFallbackPath(calls)}
              </dd>
            </div>

            {lastOkCall && (
              <div className="flex justify-between gap-3">
                <dt className="text-slate-600">Last call latency</dt>
                <dd className="tabular-nums font-medium text-slate-900">
                  {formatDurationMs(lastOkCall.latency_ms)}
                </dd>
              </div>
            )}

            <div className="flex justify-between gap-3 border-t border-slate-200 pt-2">
              <dt className="text-slate-600">Runtime cost</dt>
              <dd className="tabular-nums font-semibold text-teal-900">
                {`${formatEur(run?.telemetry.cost_eur ?? 0)} (free tier)`}
              </dd>
            </div>

            <div className="flex justify-between gap-3">
              <dt className="text-slate-600">Paid providers</dt>
              <dd className="font-medium text-slate-700">
                none (blocked by policy)
              </dd>
            </div>
          </dl>
        </section>
      )}
    </div>
  );
}
