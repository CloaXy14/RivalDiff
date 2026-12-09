import * as Dialog from "@radix-ui/react-dialog";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ProviderBadge } from "../components/ProviderBadge";
import { Stepper } from "../components/Stepper";
import {
  ApiError,
  deleteRun,
  fetchAuditJson,
  fetchAuditTextExport,
  useRunQuery,
} from "../lib/api";
import {
  formatDurationMs,
  formatEur,
  formatNumber,
  formatPercent,
  formatRelativeOrIso,
  humanizeEnum,
  truncateHash,
} from "../lib/format";
import type { AuditActor, AuditEvent } from "../lib/schemas";

const GENESIS_HASH = "0".repeat(64);

function triggerDownload(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}

function checkChainLinks(events: readonly AuditEvent[]): {
  intact: boolean;
  head: string;
} {
  if (events.length === 0) {
    return { intact: true, head: GENESIS_HASH };
  }
  let expectedPrev = GENESIS_HASH;
  for (let idx = 0; idx < events.length; idx += 1) {
    const ev = events[idx];
    if (ev.seq !== idx + 1 || ev.prev_hash !== expectedPrev || !ev.hash) {
      return { intact: false, head: events[events.length - 1].hash };
    }
    expectedPrev = ev.hash;
  }
  return { intact: true, head: events[events.length - 1].hash };
}

const ACTOR_BADGE_STYLES: Record<
  AuditActor,
  { label: string; classes: string }
> = {
  system: {
    label: "⚙ system",
    classes: "border-slate-300 bg-slate-100 text-slate-800",
  },
  llm: {
    label: "✦ llm",
    classes: "border-amber-300 bg-amber-50 text-amber-950",
  },
  founder: {
    label: "● founder",
    classes: "border-teal-300 bg-teal-50 text-teal-900",
  },
};

export default function Audit() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { data: run, isLoading, error, refetch } = useRunQuery(id);

  const [downloading, setDownloading] = useState<string | null>(null);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const isNotFound = error instanceof ApiError && error.status === 404;

  const handleDownloadText = async (kind: "audit.md" | "battlecard.md") => {
    if (!id) {
      return;
    }
    setActionError(null);
    setDownloading(kind);
    try {
      const text = await fetchAuditTextExport(id, kind);
      triggerDownload(
        `rivaldiff-${id}-${kind}`,
        text,
        "text/markdown;charset=utf-8",
      );
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : `Failed to download ${kind}.`,
      );
    } finally {
      setDownloading(null);
    }
  };

  const handleDownloadJson = async () => {
    if (!id) {
      return;
    }
    setActionError(null);
    setDownloading("audit.json");
    try {
      const log = await fetchAuditJson(id);
      triggerDownload(
        `rivaldiff-${id}-audit.json`,
        JSON.stringify(log, null, 2),
        "application/json;charset=utf-8",
      );
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Failed to download audit.json.",
      );
    } finally {
      setDownloading(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!id) {
      return;
    }
    setActionError(null);
    setDeleting(true);
    try {
      await deleteRun(id);
      queryClient.removeQueries({ queryKey: ["run", id] });
      setDeleteDialogOpen(false);
      navigate("/");
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Failed to delete run.",
      );
      setDeleting(false);
    }
  };

  const chainStatus = run ? checkChainLinks(run.events) : null;

  return (
    <section aria-labelledby="route-heading" className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h1
          id="route-heading"
          className="text-2xl font-semibold tracking-tight text-slate-900"
        >
          Decision Audit Log
        </h1>
        <span className="rounded-md border border-slate-200 bg-white px-2.5 py-1 font-mono text-xs text-slate-700">
          {`run ${id ?? ""}`}
        </span>
      </div>

      {isNotFound ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6">
          <h2 className="text-base font-semibold text-slate-900">
            Run not found or expired
          </h2>
          <p className="mt-1.5 text-sm text-slate-600">
            This monitoring run does not exist or has already been deleted.
          </p>
          <div className="mt-4">
            <Link
              to="/"
              className="inline-flex rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
            >
              Back to Setup
            </Link>
          </div>
        </div>
      ) : error ? (
        <div
          role="alert"
          className="rounded-xl border border-rose-300 bg-rose-50 p-5 text-sm text-rose-950"
        >
          <p className="font-semibold">Unable to load audit log</p>
          <p className="mt-1 text-xs">{error.message}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => {
                void refetch();
              }}
              className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
            >
              Retry
            </button>
            <Link
              to="/"
              className="rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50"
            >
              Back to Setup
            </Link>
          </div>
        </div>
      ) : isLoading || !run ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
          Loading SHA-256 hash-chained Decision Audit Log…
        </div>
      ) : (
        <>
          <Stepper state={run.state} activeScreen="audit" />

          {actionError && (
            <div
              role="alert"
              className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-950"
            >
              {actionError}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex flex-wrap items-center gap-2">
              {chainStatus && (
                <span
                  className={`inline-flex items-center rounded-full border px-3 py-1 font-mono text-xs font-medium ${
                    chainStatus.intact
                      ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                      : "border-rose-300 bg-rose-50 text-rose-900"
                  }`}
                >
                  {chainStatus.intact
                    ? `Chain intact · head ${truncateHash(chainStatus.head)}`
                    : `Chain mismatch · head ${truncateHash(chainStatus.head)}`}
                </span>
              )}
              <span className="text-xs text-slate-600">
                {`${formatNumber(run.events.length)} events`}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={downloading !== null}
                onClick={() => {
                  void handleDownloadText("audit.md");
                }}
                className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {downloading === "audit.md" ? "Downloading…" : "Download .md"}
              </button>
              <button
                type="button"
                disabled={downloading !== null}
                onClick={() => {
                  void handleDownloadJson();
                }}
                className="rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
              >
                {downloading === "audit.json"
                  ? "Downloading…"
                  : "Download .json"}
              </button>
              <button
                type="button"
                disabled={downloading !== null}
                onClick={() => {
                  void handleDownloadText("battlecard.md");
                }}
                className="rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
              >
                {downloading === "battlecard.md"
                  ? "Downloading…"
                  : "Download battlecard.md"}
              </button>

              <Dialog.Root
                open={deleteDialogOpen}
                onOpenChange={setDeleteDialogOpen}
              >
                <Dialog.Trigger asChild>
                  <button
                    type="button"
                    className="rounded-lg border border-rose-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-50"
                  >
                    Delete this run
                  </button>
                </Dialog.Trigger>
                <Dialog.Portal>
                  <Dialog.Overlay className="fixed inset-0 z-40 bg-slate-950/40 backdrop-blur-[1px]" />
                  <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-slate-200 bg-white p-6 text-slate-900 shadow-xl focus:outline-none">
                    <Dialog.Title className="text-base font-semibold text-slate-900">
                      Delete this run?
                    </Dialog.Title>
                    <Dialog.Description className="mt-2 text-sm leading-6 text-slate-600">
                      {`This permanently deletes run ${id} and all snapshots, signals, decisions, drafts, and audit events from the database.`}
                    </Dialog.Description>
                    <div className="mt-5 flex flex-wrap justify-end gap-2">
                      <Dialog.Close asChild>
                        <button
                          type="button"
                          disabled={deleting}
                          className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50"
                        >
                          Cancel
                        </button>
                      </Dialog.Close>
                      <button
                        type="button"
                        disabled={deleting}
                        onClick={() => {
                          void handleConfirmDelete();
                        }}
                        className="rounded-lg bg-rose-700 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-800 disabled:opacity-50"
                      >
                        {deleting ? "Deleting…" : "Confirm delete"}
                      </button>
                    </div>
                  </Dialog.Content>
                </Dialog.Portal>
              </Dialog.Root>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <h2 className="text-base font-semibold text-slate-900">
              Cognitive &amp; Gate Metrics
            </h2>
            <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  Signals
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-slate-900">
                  {formatNumber(run.cognitive_metrics.signals_total)}
                </dd>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  Gut → final shifts
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-slate-900">
                  {formatNumber(run.cognitive_metrics.gut_final_changed)}
                </dd>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  Gut skipped
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-slate-900">
                  {formatNumber(run.cognitive_metrics.gut_skipped)}
                </dd>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  AI label overrides
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-slate-900">
                  {formatNumber(run.cognitive_metrics.overrides)}
                </dd>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  Unverified overrides
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-slate-900">
                  {formatNumber(run.cognitive_metrics.unverified_overrides)}
                </dd>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  Mean time / signal
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-slate-900">
                  {formatDurationMs(
                    run.cognitive_metrics.mean_time_per_signal_ms,
                  )}
                </dd>
              </div>
            </dl>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-base font-semibold text-slate-900">
                Frugality &amp; LLM Usage
              </h2>
              <span className="tabular-nums text-xs font-medium text-teal-900">
                {`${formatPercent(run.frugality.saved_pct_clean)} saved vs clean · ${formatPercent(
                  run.frugality.saved_pct_raw,
                )} vs raw HTML · ${formatEur(run.telemetry.cost_eur)}`}
              </span>
            </div>

            {run.llm_calls.length === 0 ? (
              <p className="mt-3 text-xs text-slate-600">
                0 LLM calls executed for this run.
              </p>
            ) : (
              <div className="mt-4 overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-600">
                      <th className="py-2 pr-3 font-semibold">Call</th>
                      <th className="py-2 pr-3 font-semibold">Provider / Model</th>
                      <th className="py-2 pr-3 font-semibold">Status</th>
                      <th className="py-2 pr-3 font-semibold">Tokens (in/out)</th>
                      <th className="py-2 pr-3 font-semibold">Source</th>
                      <th className="py-2 font-semibold">Latency</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {run.llm_calls.map((call, idx) => (
                      <tr key={`${call.call_no}-${call.attempt}-${idx}`}>
                        <td className="tabular-nums py-2.5 pr-3 font-mono text-slate-800">
                          {`#${call.call_no}.${call.attempt}`}
                        </td>
                        <td className="py-2.5 pr-3">
                          <ProviderBadge
                            provider={call.provider}
                            model={call.model}
                            replayed={call.replayed}
                            byok={call.byok}
                          />
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-[11px] text-slate-800">
                          {call.chaos_injected
                            ? `${call.status} (chaos)`
                            : call.status}
                        </td>
                        <td className="tabular-nums py-2.5 pr-3 text-slate-800">
                          {`${formatNumber(call.prompt_tokens)} / ${formatNumber(
                            call.completion_tokens,
                          )}`}
                        </td>
                        <td className="py-2.5 pr-3 text-slate-700">
                          {call.tokens_source}
                        </td>
                        <td className="tabular-nums py-2.5 text-slate-800">
                          {formatDurationMs(call.latency_ms)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <h2 className="text-base font-semibold text-slate-900">
              Chronological Event Chain
            </h2>
            <ol className="mt-4 space-y-2.5">
              {run.events.map((ev) => {
                const actorStyle = ACTOR_BADGE_STYLES[ev.actor];
                return (
                  <li
                    key={ev.seq}
                    className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="tabular-nums font-mono text-[11px] font-semibold text-slate-700">
                          {`#${ev.seq}`}
                        </span>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${actorStyle.classes}`}
                        >
                          {actorStyle.label}
                        </span>
                        <span className="font-semibold text-slate-900">
                          {humanizeEnum(ev.type)}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 font-mono text-[11px] text-slate-600">
                        <span>{formatRelativeOrIso(ev.ts)}</span>
                        <span title={ev.hash}>{truncateHash(ev.hash)}</span>
                      </div>
                    </div>
                    {Object.keys(ev.payload).length > 0 && (
                      <pre className="mt-2 overflow-x-auto rounded border border-slate-200 bg-white p-2 font-mono text-[11px] leading-4 text-slate-700">
                        {JSON.stringify(ev.payload)}
                      </pre>
                    )}
                  </li>
                );
              })}
            </ol>
          </div>
        </>
      )}
    </section>
  );
}
