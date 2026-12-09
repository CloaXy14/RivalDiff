import type { DiffChunk } from "../lib/schemas";

export interface DiffViewProps {
  chunks?: DiffChunk[];
  beforeQuote?: string;
  afterQuote?: string;
  sourceUrl?: string;
  sectionLabel?: string;
  op?: string;
}

function toSafeHttpUrl(rawUrl: string | undefined): string | null {
  if (!rawUrl) {
    return null;
  }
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

function opBadgeClasses(op: string): string {
  const normalized = op.toLowerCase();
  if (normalized === "added") {
    return "border-emerald-300 bg-emerald-50 text-emerald-900";
  }
  if (normalized === "removed") {
    return "border-rose-300 bg-rose-50 text-rose-900";
  }
  if (normalized === "modified" || normalized === "replaced") {
    return "border-amber-300 bg-amber-50 text-amber-950";
  }
  return "border-slate-300 bg-slate-100 text-slate-800";
}

interface RenderItem {
  key: string;
  url: string;
  sectionLabel: string;
  op: string;
  beforeText: string;
  afterText: string;
  score?: number;
  keywordsAdded: string[];
  keywordsRemoved: string[];
}

export function DiffView({
  chunks,
  beforeQuote = "",
  afterQuote = "",
  sourceUrl = "",
  sectionLabel = "",
  op = "modified",
}: DiffViewProps) {
  const items: RenderItem[] =
    chunks && chunks.length > 0
      ? chunks.map((chunk) => ({
          key: chunk.chunk_id,
          url: chunk.url,
          sectionLabel: chunk.section_label,
          op: chunk.op,
          beforeText: chunk.before_text,
          afterText: chunk.after_text,
          score: chunk.score,
          keywordsAdded: chunk.keywords_added,
          keywordsRemoved: chunk.keywords_removed,
        }))
      : [
          {
            key: "quote-fallback",
            url: sourceUrl,
            sectionLabel,
            op,
            beforeText: beforeQuote,
            afterText: afterQuote,
            keywordsAdded: [],
            keywordsRemoved: [],
          },
        ];

  return (
    <div className="space-y-3">
      {items.map((item) => {
        const safeHref = toSafeHttpUrl(item.url);

        return (
          <div
            key={item.key}
            className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm sm:p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2.5">
              <div className="min-w-0 flex-1 text-xs text-slate-700">
                <div className="flex flex-wrap items-center gap-1.5">
                  {safeHref ? (
                    <a
                      href={safeHref}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="truncate font-mono text-xs font-medium text-teal-800 underline decoration-teal-300 underline-offset-2 hover:text-teal-950"
                    >
                      {item.url}
                    </a>
                  ) : item.url ? (
                    <span className="truncate font-mono text-xs text-slate-700">
                      {item.url}
                    </span>
                  ) : null}

                  {item.sectionLabel ? (
                    <span className="text-slate-600">
                      {item.url ? "› " : ""}
                      <span className="font-medium text-slate-900">
                        {item.sectionLabel}
                      </span>
                    </span>
                  ) : null}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {item.op ? (
                  <span
                    className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${opBadgeClasses(item.op)}`}
                  >
                    {item.op}
                  </span>
                ) : null}

                {typeof item.score === "number" && Number.isFinite(item.score) ? (
                  <span className="tabular-nums inline-flex items-center rounded-full border border-slate-300 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-800">
                    {`Score ${item.score.toFixed(2)}`}
                  </span>
                ) : null}

                {safeHref ? (
                  <a
                    href={safeHref}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center rounded-md border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-800 hover:bg-slate-50"
                  >
                    open src
                  </a>
                ) : null}
              </div>
            </div>

            <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
              <div className="rounded-lg border border-rose-200 bg-rose-50/50 p-3">
                <div className="text-[11px] font-bold uppercase tracking-wider text-rose-900">
                  BEFORE
                </div>
                <p className="mt-1.5 whitespace-pre-wrap break-words text-sm leading-6 text-slate-900">
                  {item.beforeText ? item.beforeText : "— (none before)"}
                </p>
              </div>

              <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-3">
                <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-900">
                  AFTER
                </div>
                <p className="mt-1.5 whitespace-pre-wrap break-words text-sm leading-6 text-slate-900">
                  {item.afterText ? item.afterText : "— (removed)"}
                </p>
              </div>
            </div>

            {item.keywordsAdded.length > 0 || item.keywordsRemoved.length > 0 ? (
              <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-2.5">
                <span className="text-[11px] font-medium text-slate-600">
                  Keywords:
                </span>
                {item.keywordsAdded.map((kw, index) => (
                  <span
                    key={`add-${index}-${kw}`}
                    className="inline-flex items-center rounded-full border border-emerald-300 bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-900"
                  >
                    {`+ ${kw}`}
                  </span>
                ))}
                {item.keywordsRemoved.map((kw, index) => (
                  <span
                    key={`rem-${index}-${kw}`}
                    className="inline-flex items-center rounded-full border border-rose-300 bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-900"
                  >
                    {`- ${kw}`}
                  </span>
                ))}
              </div>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
