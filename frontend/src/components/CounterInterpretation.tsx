import { humanizeEnum } from "../lib/format";
import type { CounterInterpretation as CounterInterpretationType } from "../lib/schemas";

export interface CounterInterpretationProps {
  counter?: CounterInterpretationType | null;
  emptyMessage?: string;
  className?: string;
}

export function CounterInterpretation({
  counter,
  emptyMessage = "No AI counter-interpretation is attached to this signal.",
  className = "",
}: CounterInterpretationProps) {
  const alternative = counter?.alternative_explanation;
  const body = counter?.why_you_might_ignore_this?.trim();
  const confirmBy = counter?.evidence_that_would_confirm?.trim();

  return (
    <section
      aria-label="Why you might ignore this"
      className={`rounded-xl border border-amber-300 bg-amber-50/90 p-4 text-amber-950 ${className}`.trim()}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-amber-950">
          Why you might ignore this
        </h3>
        {alternative ? (
          <span className="inline-flex items-center rounded-full border border-amber-400 bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-950">
            {humanizeEnum(alternative)}
          </span>
        ) : null}
      </div>

      <p className="mt-2.5 whitespace-pre-wrap text-sm leading-6 text-amber-950">
        {body || emptyMessage}
      </p>

      {confirmBy ? (
        <p className="mt-3 border-t border-amber-200 pt-2.5 text-xs font-medium leading-5 text-amber-950">
          {`Confirm by: ${confirmBy}`}
        </p>
      ) : null}
    </section>
  );
}
