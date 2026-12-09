import { useState } from "react";
import { STANCE_CARDS } from "../content/stances";
import { humanizeEnum } from "../lib/format";
import type {
  BattlecardContent,
  CopyContent,
  Draft,
  DraftReviewIn,
  DraftReviewStatus,
} from "../lib/schemas";
import { EvidenceBadge } from "./EvidenceBadge";

export interface DraftCardProps {
  draft: Draft;
  onReview: (draftId: string, payload: DraftReviewIn) => Promise<boolean> | boolean;
  isSubmitting?: boolean;
  readOnly?: boolean;
}

function isBattlecardContent(
  content: Draft["content"],
): content is BattlecardContent {
  return "entry" in content && "verified_citation" in content;
}

function isCopyContent(content: Draft["content"]): content is CopyContent {
  return "suggestion" in content;
}

function safeHttpUrl(rawUrl: string): string | null {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

function formatBattlecardForEdit(content: BattlecardContent): string {
  const bullets = content.entry.talk_track
    .map((line) => `- ${line}`)
    .join("\n");
  return [
    `Competitor move: ${content.entry.competitor_move}`,
    "",
    "Talk track:",
    bullets,
    "",
    `Objection response: ${content.entry.objection_response}`,
  ].join("\n");
}

const REVIEW_BADGE_STYLES: Record<
  DraftReviewStatus,
  { label: string; classes: string }
> = {
  pending: {
    label: "Pending review",
    classes: "border-amber-300 bg-amber-50 text-amber-950",
  },
  accepted: {
    label: "Accepted",
    classes: "border-emerald-300 bg-emerald-50 text-emerald-900",
  },
  edited: {
    label: "Edited",
    classes: "border-teal-300 bg-teal-50 text-teal-900",
  },
  rejected: {
    label: "Rejected",
    classes: "border-rose-300 bg-rose-50 text-rose-900",
  },
};

export function DraftCard({
  draft,
  onReview,
  isSubmitting = false,
  readOnly = false,
}: DraftCardProps) {
  const [editing, setEditing] = useState(false);
  const [editText, setEditText] = useState("");
  const [editError, setEditError] = useState<string | null>(null);

  const isPending = draft.review_status === "pending";
  const statusStyle = REVIEW_BADGE_STYLES[draft.review_status];

  const getInitialEditText = (): string => {
    if (draft.edited_text && draft.edited_text.trim().length > 0) {
      return draft.edited_text;
    }
    if (isBattlecardContent(draft.content)) {
      return formatBattlecardForEdit(draft.content);
    }
    if (isCopyContent(draft.content)) {
      return draft.content.suggestion.draft_text;
    }
    return "";
  };

  const openEditor = () => {
    if (readOnly) {
      return;
    }
    setEditText(getInitialEditText());
    setEditError(null);
    setEditing(true);
  };

  const handleSaveEdit = async () => {
    if (readOnly) {
      return;
    }
    const trimmed = editText.trim();
    if (!trimmed) {
      setEditError("Edited text cannot be empty.");
      return;
    }
    setEditError(null);
    const ok = await onReview(draft.id, {
      review_status: "edited",
      edited_text: trimmed,
    });
    if (ok) {
      setEditing(false);
    }
  };

  const handleAccept = async () => {
    if (readOnly) {
      return;
    }
    setEditError(null);
    const ok = await onReview(draft.id, { review_status: "accepted" });
    if (ok) {
      setEditing(false);
    }
  };

  const handleReject = async () => {
    if (readOnly) {
      return;
    }
    setEditError(null);
    const ok = await onReview(draft.id, { review_status: "rejected" });
    if (ok) {
      setEditing(false);
    }
  };

  return (
    <article
      className={`relative overflow-hidden rounded-xl border bg-white p-5 sm:p-6 ${
        draft.review_status === "rejected"
          ? "border-slate-200 bg-slate-50/70 opacity-85"
          : "border-slate-200"
      }`}
    >
      {isPending && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute right-6 top-6 select-none -rotate-12 rounded-md border-2 border-amber-400/70 bg-amber-50/80 px-3 py-1 font-mono text-xs font-bold tracking-widest text-amber-800/80"
        >
          DRAFT
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2 pr-24">
        <span className="rounded-md border border-slate-300 bg-slate-100 px-2 py-0.5 font-mono text-xs font-medium text-slate-800">
          {draft.signal_id}
        </span>

        <span
          className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${statusStyle.classes}`}
        >
          {statusStyle.label}
        </span>

        <span className="rounded-md border border-slate-200 bg-white px-2 py-0.5 text-xs font-medium text-slate-700">
          {draft.generator === "template_fallback"
            ? "Template fallback (0 tokens)"
            : "LLM draft"}
        </span>
      </div>

      {isBattlecardContent(draft.content) && (
        <div className="mt-4 space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center rounded-md border border-slate-900 bg-slate-900 px-2.5 py-0.5 text-xs font-semibold text-white">
              {`Stance: ${
                STANCE_CARDS[draft.content.founder_stance]?.label ??
                humanizeEnum(draft.content.founder_stance)
              }`}
            </span>
            <span className="inline-flex items-center rounded-md border border-teal-200 bg-teal-50 px-2.5 py-1 text-xs font-medium text-teal-950">
              {`Because you decided: "${draft.content.founder_rationale}"`}
            </span>
          </div>

          <div>
            <h3 className="text-base font-semibold text-slate-900">
              {draft.content.entry.competitor_move}
            </h3>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-slate-800">
                {`Verified citation · ${draft.content.verified_citation.section_label}`}
              </span>
              {(() => {
                const safeHref = safeHttpUrl(
                  draft.content.verified_citation.source_url,
                );
                return safeHref ? (
                  <a
                    href={safeHref}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="font-mono text-[11px] text-teal-800 underline decoration-teal-300 underline-offset-2 hover:text-teal-950"
                  >
                    {draft.content.verified_citation.source_url}
                  </a>
                ) : (
                  <span className="font-mono text-[11px] text-slate-600">
                    {draft.content.verified_citation.source_url}
                  </span>
                );
              })()}
            </div>

            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              <div className="rounded border border-slate-200 bg-white p-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                    Before
                  </span>
                  <EvidenceBadge
                    status={draft.content.verified_citation.before_verification}
                  />
                </div>
                <p className="mt-1 text-xs leading-5 text-slate-800">
                  {draft.content.verified_citation.before_quote || "—"}
                </p>
              </div>
              <div className="rounded border border-slate-200 bg-white p-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                    After
                  </span>
                  <EvidenceBadge
                    status={draft.content.verified_citation.after_verification}
                  />
                </div>
                <p className="mt-1 text-xs leading-5 text-slate-800">
                  {draft.content.verified_citation.after_quote || "—"}
                </p>
              </div>
            </div>
          </div>

          {draft.review_status === "edited" && draft.edited_text && (
            <div className="rounded-lg border border-teal-300 bg-teal-50/60 p-3.5">
              <p className="text-xs font-semibold text-teal-950">
                Founder-edited battlecard
              </p>
              <p className="mt-1.5 whitespace-pre-wrap text-sm leading-6 text-slate-900">
                {draft.edited_text}
              </p>
            </div>
          )}

          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
              Talk track
            </h4>
            <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm leading-6 text-slate-800">
              {draft.content.entry.talk_track.map((bullet, idx) => (
                <li key={`${draft.id}-talk-${idx}`}>{bullet}</li>
              ))}
            </ul>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-white p-3">
              <p className="text-xs font-semibold text-slate-800">
                Likely buyer objection
              </p>
              <p className="mt-1 text-sm leading-6 text-slate-700">
                {draft.content.entry.likely_objection}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-3">
              <p className="text-xs font-semibold text-slate-800">
                Suggested response
              </p>
              <p className="mt-1 text-sm leading-6 text-slate-700">
                {draft.content.entry.objection_response}
              </p>
            </div>
          </div>

          <p className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-700">
            <span className="font-semibold text-slate-900">Stance risk: </span>
            {draft.content.entry.stance_risk}
          </p>
        </div>
      )}

      {isCopyContent(draft.content) && (
        <div className="mt-4 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center rounded-md border border-slate-300 bg-slate-50 px-2.5 py-0.5 text-xs font-semibold text-slate-800">
              {humanizeEnum(draft.content.suggestion.placement)}
            </span>
            {draft.review_status === "edited" && (
              <span className="inline-flex items-center rounded-md border border-teal-300 bg-teal-50 px-2 py-0.5 text-xs font-medium text-teal-900">
                Founder-edited copy
              </span>
            )}
          </div>

          <blockquote className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-sm font-medium leading-6 text-slate-900">
            {draft.review_status === "edited" && draft.edited_text
              ? draft.edited_text
              : draft.content.suggestion.draft_text}
          </blockquote>

          <p className="text-xs leading-5 text-slate-700">
            <span className="font-semibold text-slate-900">
              Why this supports your stance:{" "}
            </span>
            {draft.content.suggestion.why_this_supports_stance}
          </p>
        </div>
      )}

      {draft.flags.length > 0 && (
        <ul className="mt-4 space-y-1.5" aria-label="Deterministic draft flags">
          {draft.flags.map((flag, idx) => (
            <li
              key={`${draft.id}-flag-${idx}`}
              className="rounded-md border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs text-amber-950"
            >
              <span className="font-semibold">
                {`⚠ ${humanizeEnum(flag.code)}: `}
              </span>
              <span>{flag.detail}</span>
            </li>
          ))}
        </ul>
      )}

      {editing && (
        <div className="mt-4 space-y-2 rounded-lg border border-slate-300 bg-slate-50 p-3.5">
          <label
            htmlFor={`draft-edit-${draft.id}`}
            className="block text-xs font-semibold text-slate-800"
          >
            Edit draft text
          </label>
          <textarea
            id={`draft-edit-${draft.id}`}
            rows={isBattlecardContent(draft.content) ? 6 : 3}
            value={editText}
            onChange={(e) => {
              setEditText(e.target.value);
              if (editError) {
                setEditError(null);
              }
            }}
            className="w-full rounded-lg border border-slate-300 bg-white p-2.5 text-sm text-slate-900 focus:border-slate-900 focus:outline-none"
          />
          {editError && (
            <p role="alert" className="text-xs font-medium text-rose-700">
              {editError}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => {
                void handleSaveEdit();
              }}
              className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Save edit
            </button>
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => {
                setEditing(false);
                setEditError(null);
              }}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-200 pt-3.5">
        <button
          type="button"
          disabled={isSubmitting || readOnly}
          onClick={() => {
            void handleAccept();
          }}
          className="rounded-lg border border-emerald-700 bg-emerald-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Accept
        </button>
        <button
          type="button"
          disabled={isSubmitting || readOnly}
          onClick={openEditor}
          className="rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Edit
        </button>
        <button
          type="button"
          disabled={isSubmitting || readOnly}
          onClick={() => {
            void handleReject();
          }}
          className="rounded-lg border border-rose-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Reject
        </button>
        {readOnly && (
          <span className="ml-auto text-xs font-medium text-slate-600">
            Review locked — run is no longer awaiting draft review
          </span>
        )}
      </div>
    </article>
  );
}
