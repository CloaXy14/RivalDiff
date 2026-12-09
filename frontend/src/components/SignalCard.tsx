import { humanizeEnum } from "../lib/format";
import type { Decision, Severity, Signal, Verdict } from "../lib/schemas";

export interface SignalCardProps {
  signal: Signal;
  decision?: Decision;
  active?: boolean;
  onSelect: (signalId: string) => void;
}

function severityClasses(severity: Severity): string {
  if (severity === "high") {
    return "border-rose-300 bg-rose-50 text-rose-900";
  }
  if (severity === "medium") {
    return "border-amber-300 bg-amber-50 text-amber-950";
  }
  return "border-slate-300 bg-slate-100 text-slate-800";
}

function verdictClasses(verdict: Verdict): string {
  if (verdict === "material_threat") {
    return "border-rose-300 bg-rose-50 text-rose-900";
  }
  if (verdict === "ignore_noise") {
    return "border-slate-300 bg-slate-100 text-slate-800";
  }
  return "border-amber-300 bg-amber-50 text-amber-950";
}

export function SignalCard({
  signal,
  decision,
  active = false,
  onSelect,
}: SignalCardProps) {
  const isDecided = Boolean(decision?.decided_at);
  const headline =
    signal.llm.headline?.trim() ||
    signal.section_label?.trim() ||
    signal.signal_id;
  const severity =
    decision?.override_severity ?? signal.llm.severity_estimate ?? null;

  return (
    <button
      type="button"
      onClick={() => onSelect(signal.signal_id)}
      aria-current={active ? "true" : undefined}
      className={`w-full rounded-lg border px-3 py-2.5 text-left transition-colors focus:outline-none focus:ring-2 focus:ring-slate-900 ${
        active
          ? "border-slate-900 bg-slate-900 text-white shadow-sm"
          : "border-slate-200 bg-white text-slate-900 hover:border-slate-300 hover:bg-slate-50"
      }`}
    >
      <div className="flex items-start gap-2">
        <span
          aria-hidden="true"
          className={`mt-0.5 shrink-0 text-sm leading-none ${
            isDecided
              ? active
                ? "text-teal-300"
                : "text-teal-700"
              : active
                ? "text-slate-300"
                : "text-slate-400"
          }`}
        >
          {isDecided ? "●" : "○"}
        </span>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className={`font-mono text-[11px] font-semibold ${
                active ? "text-slate-200" : "text-slate-600"
              }`}
            >
              {signal.signal_id}
            </span>
            <span className="sr-only">
              {isDecided ? "(decided)" : "(undecided)"}
            </span>

            {signal.founder_created ? (
              <span
                className={`inline-flex items-center rounded-full border px-1.5 py-0.5 text-[10px] font-semibold ${
                  active
                    ? "border-teal-400/60 bg-teal-900/50 text-teal-100"
                    : "border-teal-300 bg-teal-50 text-teal-900"
                }`}
              >
                Manual
              </span>
            ) : null}

            {!signal.grounded ? (
              <span
                className={`inline-flex items-center rounded-full border px-1.5 py-0.5 text-[10px] font-semibold ${
                  active
                    ? "border-rose-400/60 bg-rose-900/50 text-rose-100"
                    : "border-rose-300 bg-rose-50 text-rose-900"
                }`}
              >
                Unverified
              </span>
            ) : null}
          </div>

          <p
            className={`mt-1 line-clamp-2 text-xs font-medium leading-4 ${
              active ? "text-white" : "text-slate-900"
            }`}
          >
            {headline}
          </p>

          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {severity ? (
              <span
                className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${
                  active
                    ? "border-slate-600 bg-slate-800 text-slate-100"
                    : severityClasses(severity)
                }`}
              >
                {severity}
              </span>
            ) : null}

            {decision?.verdict ? (
              <span
                className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                  active
                    ? "border-slate-500 bg-slate-800 text-slate-100"
                    : verdictClasses(decision.verdict)
                }`}
              >
                {humanizeEnum(decision.verdict)}
              </span>
            ) : null}
          </div>
        </div>
      </div>
    </button>
  );
}
