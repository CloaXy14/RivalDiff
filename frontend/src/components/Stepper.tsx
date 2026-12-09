export type RunState =
  | "CREATED"
  | "INGESTING"
  | "FAILED"
  | "BASELINE_SAVED"
  | "DIFFING"
  | "NO_MATERIAL_CHANGE"
  | "CLASSIFYING"
  | "AWAITING_HUMAN_REVIEW"
  | "LLM_UNAVAILABLE"
  | "DECISIONS_SUBMITTED"
  | "COMPLETED_NO_ACTION"
  | "SYNTHESIZING"
  | "AWAITING_DRAFT_REVIEW"
  | "COMPLETED";

export type StepperScreen = "progress" | "no-change" | "gate" | "outputs" | "audit";

export interface StepperProps {
  state: RunState;
  activeScreen?: StepperScreen;
}

type StepStatus = "completed" | "active" | "upcoming" | "error" | "skipped";

interface StepConfig {
  id: string;
  label: string;
  status: StepStatus;
  detail?: string;
}

function deriveSteps(state: RunState, activeScreen?: StepperScreen): StepConfig[] {
  const labels = [
    { id: "ingest", label: "Ingest" },
    { id: "diff", label: "Diff" },
    { id: "ai_read", label: "AI read" },
    { id: "decision", label: "Your decision" },
    { id: "outputs", label: "Outputs" },
  ];

  const statuses: StepStatus[] = ["upcoming", "upcoming", "upcoming", "upcoming", "upcoming"];
  const details: Array<string | undefined> = [undefined, undefined, undefined, undefined, undefined];

  switch (state) {
    case "CREATED":
    case "INGESTING":
      statuses[0] = "active";
      break;
    case "FAILED":
      statuses[0] = "error";
      details[0] = "Failed";
      break;
    case "BASELINE_SAVED":
      statuses[0] = "completed";
      statuses[1] = "skipped";
      statuses[2] = "skipped";
      statuses[3] = "skipped";
      statuses[4] = "skipped";
      details[1] = "Baseline saved";
      break;
    case "DIFFING":
      statuses[0] = "completed";
      statuses[1] = "active";
      break;
    case "NO_MATERIAL_CHANGE":
      statuses[0] = "completed";
      statuses[1] = "completed";
      statuses[2] = "skipped";
      statuses[3] = "skipped";
      statuses[4] = "skipped";
      details[2] = "Short-circuit (0 tokens)";
      break;
    case "CLASSIFYING":
      statuses[0] = "completed";
      statuses[1] = "completed";
      statuses[2] = "active";
      break;
    case "LLM_UNAVAILABLE":
      statuses[0] = "completed";
      statuses[1] = "completed";
      statuses[2] = "error";
      details[2] = "AI unavailable";
      if (activeScreen === "gate") {
        statuses[3] = "active";
        details[3] = "Manual review";
      }
      break;
    case "AWAITING_HUMAN_REVIEW":
      statuses[0] = "completed";
      statuses[1] = "completed";
      statuses[2] = "completed";
      statuses[3] = "active";
      break;
    case "DECISIONS_SUBMITTED":
      statuses[0] = "completed";
      statuses[1] = "completed";
      statuses[2] = "completed";
      statuses[3] = "completed";
      statuses[4] = activeScreen === "outputs" ? "active" : "upcoming";
      break;
    case "COMPLETED_NO_ACTION":
      statuses[0] = "completed";
      statuses[1] = "completed";
      statuses[2] = "completed";
      statuses[3] = "completed";
      statuses[4] = "skipped";
      details[4] = "No threats";
      break;
    case "SYNTHESIZING":
    case "AWAITING_DRAFT_REVIEW":
      statuses[0] = "completed";
      statuses[1] = "completed";
      statuses[2] = "completed";
      statuses[3] = "completed";
      statuses[4] = "active";
      break;
    case "COMPLETED":
      statuses[0] = "completed";
      statuses[1] = "completed";
      statuses[2] = "completed";
      statuses[3] = "completed";
      statuses[4] = "completed";
      break;
  }

  return labels.map((item, idx) => ({
    ...item,
    status: statuses[idx],
    detail: details[idx],
  }));
}

function StepIcon({ status, index }: { status: StepStatus; index: number }) {
  if (status === "completed") {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-teal-700 text-xs font-semibold text-white"
      >
        ✓
      </span>
    );
  }
  if (status === "active") {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border-2 border-slate-900 bg-slate-900 text-xs font-semibold text-white"
      >
        <span className="h-2 w-2 animate-pulse rounded-full bg-teal-300" />
      </span>
    );
  }
  if (status === "error") {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-rose-700 text-xs font-semibold text-white"
      >
        !
      </span>
    );
  }
  if (status === "skipped") {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-slate-300 bg-slate-100 text-xs font-medium text-slate-600"
      >
        –
      </span>
    );
  }
  return (
    <span
      aria-hidden="true"
      className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-slate-300 bg-white text-xs font-medium text-slate-700"
    >
      {index + 1}
    </span>
  );
}

export function Stepper({ state, activeScreen }: StepperProps) {
  const steps = deriveSteps(state, activeScreen);

  return (
    <nav aria-label="Pipeline stages" className="rounded-xl border border-slate-200 bg-white p-3 sm:p-4">
      <ol className="grid grid-cols-1 gap-2 sm:grid-cols-5 sm:gap-3">
        {steps.map((step, index) => {
          const isCurrent = step.status === "active";
          const containerClasses =
            step.status === "completed"
              ? "border-teal-200 bg-teal-50/70 text-teal-950"
              : step.status === "active"
                ? "border-slate-900 bg-slate-50 text-slate-950"
                : step.status === "error"
                  ? "border-rose-300 bg-rose-50 text-rose-950"
                  : step.status === "skipped"
                    ? "border-slate-200 bg-slate-50 text-slate-700"
                    : "border-slate-200 bg-white text-slate-700";

          return (
            <li
              key={step.id}
              aria-current={isCurrent ? "step" : undefined}
              className={`flex items-center gap-2.5 rounded-lg border px-3 py-2 text-xs ${containerClasses}`}
            >
              <StepIcon status={step.status} index={index} />
              <div className="min-w-0">
                <div className="truncate font-semibold">{step.label}</div>
                {step.detail ? (
                  <div className="truncate text-[11px] font-medium opacity-85">{step.detail}</div>
                ) : null}
              </div>
            </li>
          );
        })}
      </ol>

      {state === "NO_MATERIAL_CHANGE" ? (
        <p className="mt-2.5 rounded-md border border-teal-200 bg-teal-50 px-3 py-1.5 text-xs font-medium text-teal-950">
          Short-circuited after Stage 2: no material changes found (0 LLM tokens spent).
        </p>
      ) : null}

      {state === "LLM_UNAVAILABLE" ? (
        <p className="mt-2.5 rounded-md border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-950">
          All free-tier LLM providers are currently unavailable. Retry, add a free BYOK key, or review material diff chunks manually.
        </p>
      ) : null}

      {state === "FAILED" ? (
        <p className="mt-2.5 rounded-md border border-rose-300 bg-rose-50 px-3 py-1.5 text-xs font-medium text-rose-950">
          Pipeline stopped with an error before reaching the gate.
        </p>
      ) : null}
    </nav>
  );
}
