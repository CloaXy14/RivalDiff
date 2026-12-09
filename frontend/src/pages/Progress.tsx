import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ByokModal } from "../components/ByokModal";
import { ProviderBadge } from "../components/ProviderBadge";
import { Stepper } from "../components/Stepper";
import {
  ApiError,
  isActiveRunState,
  retryClassification,
  useRunQuery,
} from "../lib/api";
import { useByok } from "../lib/byok";
import { formatNumber, formatTokens } from "../lib/format";

export default function Progress() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { getHeaders } = useByok();
  const { data: run, isLoading, error, refetch } = useRunQuery(id);

  const [retrying, setRetrying] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (!id || !run) {
      return;
    }
    if (run.state === "NO_MATERIAL_CHANGE") {
      navigate(`/run/${id}/no-change`, { replace: true });
    } else if (run.state === "AWAITING_HUMAN_REVIEW") {
      navigate(`/run/${id}/gate`, { replace: true });
    }
  }, [id, navigate, run]);

  const handleRetryClassification = async () => {
    if (!id) {
      return;
    }
    setActionError(null);
    setRetrying(true);
    try {
      await retryClassification(id, getHeaders());
      await queryClient.invalidateQueries({ queryKey: ["run", id] });
      await refetch();
    } catch (err) {
      setActionError(
        err instanceof ApiError
          ? err.message
          : "Unable to retry AI classification.",
      );
    } finally {
      setRetrying(false);
    }
  };

  const isNotFound = error instanceof ApiError && error.status === 404;
  const totalTokens = run
    ? run.telemetry.prompt_tokens +
      run.telemetry.completion_tokens +
      run.telemetry.reasoning_tokens
    : 0;
  const latestOkCall = run
    ? [...run.llm_calls].reverse().find((call) => call.status === "ok")
    : undefined;

  return (
    <section aria-labelledby="route-heading" className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h1
          id="route-heading"
          className="text-2xl font-semibold tracking-tight text-slate-900"
        >
          Pipeline Progress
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
            This monitoring run does not exist or has expired past its retention
            window.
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
          <p className="font-semibold">Unable to load pipeline progress</p>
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
          Loading deterministic ingest, diff, and classification status…
        </div>
      ) : (
        <>
          <Stepper state={run.state} activeScreen="progress" />

          {actionError && (
            <div
              role="alert"
              className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-950"
            >
              {actionError}
            </div>
          )}

          <div className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-900">
                Deterministic Stage Summary
              </h2>
              <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-mono text-xs font-medium text-slate-800">
                {isActiveRunState(run.state)
                  ? `${run.state} · polling every 1s`
                  : run.state}
              </span>
            </div>

            <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  Snapshots
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-slate-900">
                  {formatNumber(run.snapshots.length)}
                </dd>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  Raw edits
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-slate-900">
                  {formatNumber(run.diff.raw_changed_blocks)}
                </dd>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  Noise suppressed
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-teal-900">
                  {formatNumber(run.diff.noise_report.suppressed_count)}
                </dd>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  Material chunks
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-slate-900">
                  {formatNumber(run.diff.material_chunk_ids.length)}
                </dd>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt className="text-[11px] font-medium text-slate-600">
                  LLM tokens so far
                </dt>
                <dd className="tabular-nums mt-1 text-lg font-semibold text-slate-900">
                  {formatTokens(totalTokens)}
                </dd>
              </div>
            </dl>

            {latestOkCall && (
              <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-200 pt-3 text-xs text-slate-700">
                <span>Latest model response:</span>
                <ProviderBadge
                  provider={latestOkCall.provider}
                  model={latestOkCall.model}
                  replayed={latestOkCall.replayed}
                  byok={latestOkCall.byok}
                />
              </div>
            )}
          </div>

          {run.state === "BASELINE_SAVED" && (
            <div className="rounded-xl border border-teal-300 bg-teal-50 p-5 text-teal-950">
              <h2 className="text-base font-semibold">
                Baseline saved — no previous snapshot existed yet.
              </h2>
              <p className="mt-1 text-sm leading-6">
                Run again later to detect changes against this saved T-1
                baseline.
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                <Link
                  to="/"
                  className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  Back to Setup
                </Link>
                <Link
                  to={`/run/${id}/audit`}
                  className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50"
                >
                  View Audit Log
                </Link>
              </div>
            </div>
          )}

          {run.state === "LLM_UNAVAILABLE" && (
            <div
              role="alert"
              className="rounded-xl border border-amber-300 bg-amber-50 p-5 text-amber-950"
            >
              <h2 className="text-base font-semibold">
                Free-tier AI providers unavailable
              </h2>
              <p className="mt-1 text-sm leading-6">
                {run.error_message ||
                  "All configured free-tier LLM providers are currently unavailable or rate-limited. You can retry, add your own free BYOK key, or inspect material diff chunks manually."}
              </p>
              <div className="mt-4 flex flex-wrap items-center gap-2.5">
                <button
                  type="button"
                  disabled={retrying}
                  onClick={() => {
                    void handleRetryClassification();
                  }}
                  className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {retrying ? "Retrying…" : "Retry AI classification"}
                </button>
                <ByokModal triggerLabel="Add free API key (BYOK)" />
                <button
                  type="button"
                  onClick={() => navigate(`/run/${id}/gate`)}
                  className="rounded-lg border border-amber-400 bg-white px-4 py-2 text-xs font-semibold text-amber-950 hover:bg-amber-100"
                >
                  Inspect material chunks manually
                </button>
              </div>
            </div>
          )}

          {run.state === "FAILED" && (
            <div
              role="alert"
              className="rounded-xl border border-rose-300 bg-rose-50 p-5 text-rose-950"
            >
              <h2 className="text-base font-semibold">Run failed</h2>
              <p className="mt-1 text-sm leading-6">
                {run.error_message ||
                  "The pipeline encountered an unexpected error."}
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                <Link
                  to="/"
                  className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  Back to Setup
                </Link>
              </div>
            </div>
          )}

          {(run.state === "DECISIONS_SUBMITTED" ||
            run.state === "SYNTHESIZING" ||
            run.state === "AWAITING_DRAFT_REVIEW" ||
            run.state === "COMPLETED" ||
            run.state === "COMPLETED_NO_ACTION") && (
            <div className="rounded-xl border border-slate-200 bg-white p-5">
              <h2 className="text-base font-semibold text-slate-900">
                Decisions recorded
              </h2>
              <p className="mt-1 text-sm text-slate-600">
                Proceed to Outputs &amp; Draft Review or inspect the Decision
                Audit Log.
              </p>
              <div className="mt-4 flex flex-wrap gap-2.5">
                <Link
                  to={`/run/${id}/outputs`}
                  className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  Go to Outputs &amp; Draft Review →
                </Link>
                <Link
                  to={`/run/${id}/audit`}
                  className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50"
                >
                  View Audit Log
                </Link>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
