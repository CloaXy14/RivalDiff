import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { DraftCard } from "../components/DraftCard";
import { Stepper } from "../components/Stepper";
import { NEEDS_MORE_EVIDENCE_CHECKLIST } from "../content/stances";
import {
  ApiError,
  fetchAuditJson,
  fetchAuditTextExport,
  reviewDraft,
  synthesizeRun,
  useRunQuery,
} from "../lib/api";
import { useByok } from "../lib/byok";
import type { DraftReviewIn } from "../lib/schemas";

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

export default function Outputs() {
  const { id } = useParams<{ id: string }>();
  const queryClient = useQueryClient();
  const { getHeaders } = useByok();
  const { data: run, isLoading, error, refetch } = useRunQuery(id);

  const [synthesizing, setSynthesizing] = useState(false);
  const [submittingDraftId, setSubmittingDraftId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);

  const isNotFound = error instanceof ApiError && error.status === 404;

  const handleGenerateNow = async () => {
    if (!id) {
      return;
    }
    setActionError(null);
    setSynthesizing(true);
    try {
      await synthesizeRun(id, getHeaders());
      await queryClient.invalidateQueries({ queryKey: ["run", id] });
      await refetch();
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Failed to synthesize outputs.",
      );
    } finally {
      setSynthesizing(false);
    }
  };

  const handleReviewDraft = async (
    draftId: string,
    payload: DraftReviewIn,
  ): Promise<boolean> => {
    if (!id) {
      return false;
    }
    setActionError(null);
    setSubmittingDraftId(draftId);
    try {
      await reviewDraft(id, draftId, payload);
      await queryClient.invalidateQueries({ queryKey: ["run", id] });
      await refetch();
      return true;
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Failed to save draft review.",
      );
      return false;
    } finally {
      setSubmittingDraftId(null);
    }
  };

  const handleExportText = async (kind: "audit.md" | "battlecard.md") => {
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

  const handleExportJson = async () => {
    if (!id) {
      return;
    }
    setActionError(null);
    setDownloading("audit.json");
    try {
      const payload = await fetchAuditJson(id);
      triggerDownload(
        `rivaldiff-${id}-audit.json`,
        JSON.stringify(payload, null, 2),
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

  const battlecards = run
    ? run.drafts.filter((d) => d.kind === "battlecard")
    : [];
  const copyDrafts = run ? run.drafts.filter((d) => d.kind === "copy") : [];
  const reviewedCount = run
    ? run.drafts.filter((d) => d.review_status !== "pending").length
    : 0;
  const deferredDecisions = run
    ? run.decisions.filter((d) => d.verdict === "needs_more_evidence")
    : [];
  const signalsById = new Map(
    (run?.signals ?? []).map((sig) => [sig.signal_id, sig]),
  );

  return (
    <section aria-labelledby="route-heading" className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h1
          id="route-heading"
          className="text-2xl font-semibold tracking-tight text-slate-900"
        >
          Outputs &amp; Draft Review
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
          <p className="font-semibold">Unable to load outputs</p>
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
          Loading stance-conditioned battlecards and copy drafts…
        </div>
      ) : (
        <>
          <Stepper state={run.state} activeScreen="outputs" />

          {actionError && (
            <div
              role="alert"
              className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-950"
            >
              {actionError}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-700">
              {run.drafts.length > 0 ? (
                <span>
                  <span className="font-semibold text-slate-900">
                    {`${reviewedCount} of ${run.drafts.length} drafts reviewed`}
                  </span>
                  {" · Review each draft individually below (no bulk approve)."}
                </span>
              ) : (
                <span>Exports remain available at any stage of review.</span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Link
                to={`/run/${id}/audit`}
                className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                View Audit Log
              </Link>
              <button
                type="button"
                disabled={downloading !== null}
                onClick={() => {
                  void handleExportText("battlecard.md");
                }}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
              >
                {downloading === "battlecard.md"
                  ? "Downloading…"
                  : "Download battlecard.md"}
              </button>
              <button
                type="button"
                disabled={downloading !== null}
                onClick={() => {
                  void handleExportText("audit.md");
                }}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
              >
                {downloading === "audit.md"
                  ? "Downloading…"
                  : "Download audit.md"}
              </button>
              <button
                type="button"
                disabled={downloading !== null}
                onClick={() => {
                  void handleExportJson();
                }}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
              >
                {downloading === "audit.json"
                  ? "Downloading…"
                  : "Download audit.json"}
              </button>
            </div>
          </div>

          {run.state === "DECISIONS_SUBMITTED" && (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-5 text-amber-950">
              <h2 className="text-base font-semibold">
                Decisions submitted — synthesis pending
              </h2>
              <p className="mt-1 text-sm leading-6">
                Your Strategic Stance Gate decisions are saved. Generate your
                stance-conditioned battlecards and copy drafts now.
              </p>
              <div className="mt-4">
                <button
                  type="button"
                  disabled={synthesizing}
                  onClick={() => {
                    void handleGenerateNow();
                  }}
                  className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {synthesizing ? "Generating outputs…" : "Generate outputs now"}
                </button>
              </div>
            </div>
          )}

          {run.state === "COMPLETED_NO_ACTION" && (
            <div className="rounded-xl border border-slate-200 bg-white p-5">
              <h2 className="text-base font-semibold text-slate-900">
                All signals were dismissed or deferred — 0 battlecards generated.
              </h2>
              <p className="mt-1 text-sm text-slate-600">
                Because no signals were marked as a Material Threat, Call #2 was
                skipped at zero tokens.
              </p>
            </div>
          )}

          {run.state === "COMPLETED" && run.drafts.length > 0 && (
            <div className="rounded-xl border border-emerald-300 bg-emerald-50 px-4 py-3 text-xs font-semibold text-emerald-900">
              All drafts reviewed — run completed and ready for export.
            </div>
          )}

          {battlecards.length > 0 && (
            <div className="space-y-4">
              <h2 className="text-base font-semibold text-slate-900">
                {`Sales Battlecards (${battlecards.length})`}
              </h2>
              <div className="space-y-4">
                {battlecards.map((draft) => (
                  <DraftCard
                    key={draft.id}
                    draft={draft}
                    onReview={handleReviewDraft}
                    isSubmitting={submittingDraftId === draft.id}
                    readOnly={run.state !== "AWAITING_DRAFT_REVIEW"}
                  />
                ))}
              </div>
            </div>
          )}

          {copyDrafts.length > 0 && (
            <div className="space-y-4">
              <h2 className="text-base font-semibold text-slate-900">
                {`Copy & Messaging Drafts (${copyDrafts.length})`}
              </h2>
              <div className="space-y-4">
                {copyDrafts.map((draft) => (
                  <DraftCard
                    key={draft.id}
                    draft={draft}
                    onReview={handleReviewDraft}
                    isSubmitting={submittingDraftId === draft.id}
                    readOnly={run.state !== "AWAITING_DRAFT_REVIEW"}
                  />
                ))}
              </div>
            </div>
          )}

          {deferredDecisions.length > 0 && (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
              <h2 className="text-base font-semibold text-slate-900">
                {`Needs More Evidence Checklists (${deferredDecisions.length})`}
              </h2>
              <p className="text-xs text-slate-600">
                Deterministic verification steps before acting on deferred
                signals.
              </p>
              <div className="space-y-3">
                {deferredDecisions.map((decision) => {
                  const sig = signalsById.get(decision.signal_id);
                  const headline =
                    sig?.llm.headline ||
                    sig?.section_label ||
                    decision.signal_id;
                  return (
                    <div
                      key={decision.signal_id}
                      className="rounded-lg border border-slate-200 bg-slate-50 p-4"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded border border-slate-300 bg-white px-2 py-0.5 font-mono text-xs font-medium text-slate-800">
                          {decision.signal_id}
                        </span>
                        <span className="text-sm font-semibold text-slate-900">
                          {headline}
                        </span>
                      </div>
                      {decision.rationale && (
                        <p className="mt-1.5 text-xs text-slate-700">
                          {`Your note: "${decision.rationale}"`}
                        </p>
                      )}
                      <ul className="mt-2.5 list-disc space-y-1 pl-5 text-xs leading-5 text-slate-800">
                        {NEEDS_MORE_EVIDENCE_CHECKLIST.map((step) => (
                          <li key={`${decision.signal_id}-${step}`}>{step}</li>
                        ))}
                      </ul>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {run.founder_to_confirm.length > 0 && (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-5">
              <h2 className="text-base font-semibold text-amber-950">
                Founder to confirm before publishing
              </h2>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-xs leading-5 text-amber-950">
                {run.founder_to_confirm.map((item, idx) => (
                  <li key={`confirm-${idx}`}>{item}</li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}
