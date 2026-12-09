import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Stepper } from "../components/Stepper";
import {
  ApiError,
  fetchAuditJson,
  fetchAuditTextExport,
  useRunQuery,
} from "../lib/api";
import { formatNumber } from "../lib/format";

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

export default function NoChange() {
  const { id } = useParams<{ id: string }>();
  const { data: run, isLoading, error, refetch } = useRunQuery(id);
  const [showMinorEdits, setShowMinorEdits] = useState(false);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);

  const isNotFound = error instanceof ApiError && error.status === 404;

  const handleDownloadMd = async () => {
    if (!id) {
      return;
    }
    setExportError(null);
    setDownloading("audit.md");
    try {
      const text = await fetchAuditTextExport(id, "audit.md");
      triggerDownload(`rivaldiff-${id}-audit.md`, text, "text/markdown;charset=utf-8");
    } catch (err) {
      setExportError(
        err instanceof ApiError ? err.message : "Failed to download audit.md",
      );
    } finally {
      setDownloading(null);
    }
  };

  const handleDownloadJson = async () => {
    if (!id) {
      return;
    }
    setExportError(null);
    setDownloading("audit.json");
    try {
      const payload = await fetchAuditJson(id);
      triggerDownload(
        `rivaldiff-${id}-audit.json`,
        JSON.stringify(payload, null, 2),
        "application/json;charset=utf-8",
      );
    } catch (err) {
      setExportError(
        err instanceof ApiError ? err.message : "Failed to download audit.json",
      );
    } finally {
      setDownloading(null);
    }
  };

  const nonMaterialChunks = run
    ? run.diff.chunks.filter((chunk) => !chunk.material)
    : [];
  const ruleEntries = run
    ? Object.entries(run.diff.noise_report.by_rule).sort((a, b) => b[1] - a[1])
    : [];

  return (
    <section aria-labelledby="route-heading" className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h1
          id="route-heading"
          className="text-2xl font-semibold tracking-tight text-slate-900"
        >
          No Material Change Detected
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
            This monitoring run does not exist or has expired.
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
          <p className="font-semibold">Unable to load short-circuit report</p>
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
          Loading deterministic noise report…
        </div>
      ) : (
        <>
          <Stepper state={run.state} activeScreen="no-change" />

          <div className="rounded-xl border border-teal-300 bg-teal-50 p-5 text-teal-950 sm:p-6">
            <h2 className="text-lg font-semibold">
              No material change detected — 0 LLM tokens spent.
            </h2>
            <p className="mt-1 text-sm leading-6">
              {`Deterministic Stage 1 & 2 filtered ${formatNumber(
                run.diff.raw_changed_blocks,
              )} raw changed blocks (${formatNumber(
                run.diff.noise_report.suppressed_count,
              )} cosmetic edits suppressed, threshold ${run.diff.threshold.toFixed(
                2,
              )}). The LLM router was never invoked.`}
            </p>
          </div>

          {exportError && (
            <div
              role="alert"
              className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-950"
            >
              {exportError}
            </div>
          )}

          <div className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <h2 className="text-base font-semibold text-slate-900">
              Noise Report
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Cosmetic rules and boilerplate filters applied deterministically
              before any LLM call.
            </p>

            {ruleEntries.length === 0 ? (
              <p className="mt-3 text-xs text-slate-600">
                No noise rules triggered.
              </p>
            ) : (
              <dl className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {ruleEntries.map(([rule, count]) => (
                  <div
                    key={rule}
                    className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
                  >
                    <dt className="font-mono font-medium text-slate-800">
                      {rule}
                    </dt>
                    <dd className="tabular-nums rounded bg-white px-2 py-0.5 font-semibold text-slate-900">
                      {`×${formatNumber(count)}`}
                    </dd>
                  </div>
                ))}
              </dl>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  {`Non-material edits (${formatNumber(nonMaterialChunks.length)})`}
                </h2>
                <p className="mt-0.5 text-xs text-slate-600">
                  Minor text changes below materiality threshold. You can still
                  inspect every suppressed edit.
                </p>
              </div>
              <button
                type="button"
                aria-expanded={showMinorEdits}
                onClick={() => setShowMinorEdits((prev) => !prev)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50"
              >
                {showMinorEdits ? "Hide non-material edits" : "Inspect non-material edits"}
              </button>
            </div>

            {showMinorEdits && (
              <div className="mt-4 space-y-3">
                {nonMaterialChunks.length === 0 ? (
                  <p className="text-xs text-slate-600">
                    All raw differences were masked by pre-diff normalization
                    and boilerplate extraction rules.
                  </p>
                ) : (
                  nonMaterialChunks.map((chunk) => (
                    <div
                      key={chunk.chunk_id}
                      className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-slate-900">
                          {`${chunk.chunk_id} · ${chunk.section_label}`}
                        </span>
                        <span className="tabular-nums font-mono text-[11px] text-slate-700">
                          {`${chunk.op} · score ${chunk.score.toFixed(2)}`}
                        </span>
                      </div>
                      <div className="mt-2 grid gap-2 sm:grid-cols-2">
                        <div className="rounded border border-slate-200 bg-white p-2">
                          <span className="text-[11px] font-semibold uppercase text-slate-500">
                            Before
                          </span>
                          <p className="mt-1 whitespace-pre-wrap text-slate-800">
                            {chunk.before_text || "—"}
                          </p>
                        </div>
                        <div className="rounded border border-slate-200 bg-white p-2">
                          <span className="text-[11px] font-semibold uppercase text-slate-500">
                            After
                          </span>
                          <p className="mt-1 whitespace-pre-wrap text-slate-800">
                            {chunk.after_text || "—"}
                          </p>
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              to={`/run/${id}/audit`}
              className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
            >
              Export audit log
            </Link>
            <button
              type="button"
              disabled={downloading !== null}
              onClick={() => {
                void handleDownloadMd();
              }}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
            >
              {downloading === "audit.md"
                ? "Downloading…"
                : "Download audit.md"}
            </button>
            <button
              type="button"
              disabled={downloading !== null}
              onClick={() => {
                void handleDownloadJson();
              }}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
            >
              {downloading === "audit.json"
                ? "Downloading…"
                : "Download audit.json"}
            </button>
            <Link
              to="/"
              className="ml-auto text-xs font-medium text-slate-700 underline decoration-slate-300 underline-offset-4 hover:text-slate-950"
            >
              Back to Setup
            </Link>
          </div>
        </>
      )}
    </section>
  );
}
