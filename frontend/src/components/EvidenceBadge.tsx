export type VerificationStatus =
  | "verified_exact"
  | "verified_normalized"
  | "empty_ok"
  | "unverified";

export type EvidenceLabel = "strong" | "moderate" | "weak";

export interface EvidenceBadgeProps {
  status?: VerificationStatus;
  label?: EvidenceLabel;
  strength?: number;
  overconfident?: boolean;
  confidenceScore?: number;
}

const VERIFICATION_STYLES: Record<
  VerificationStatus,
  { text: string; classes: string }
> = {
  verified_exact: {
    text: "✓ Exact quote",
    classes: "border-emerald-300 bg-emerald-50 text-emerald-900",
  },
  verified_normalized: {
    text: "✓ Normalized",
    classes: "border-teal-300 bg-teal-50 text-teal-900",
  },
  empty_ok: {
    text: "∅ Added/removed",
    classes: "border-slate-300 bg-slate-100 text-slate-800",
  },
  unverified: {
    text: "⚠ Unverified quote",
    classes: "border-rose-300 bg-rose-50 text-rose-900",
  },
};

const STRENGTH_STYLES: Record<EvidenceLabel, string> = {
  strong: "border-emerald-300 bg-emerald-50 text-emerald-900",
  moderate: "border-amber-300 bg-amber-50 text-amber-950",
  weak: "border-rose-300 bg-rose-50 text-rose-900",
};

function resolveEvidenceLabel(
  label: EvidenceLabel | undefined,
  strength: number | undefined,
): EvidenceLabel | undefined {
  if (label) {
    return label;
  }
  if (typeof strength === "number" && Number.isFinite(strength)) {
    if (strength >= 0.75) {
      return "strong";
    }
    if (strength >= 0.45) {
      return "moderate";
    }
    return "weak";
  }
  return undefined;
}

export function EvidenceBadge({
  status,
  label,
  strength,
  overconfident,
  confidenceScore,
}: EvidenceBadgeProps) {
  const resolvedLabel = resolveEvidenceLabel(label, strength);
  const hasStrength = typeof strength === "number" && Number.isFinite(strength);
  const hasConfidence =
    typeof confidenceScore === "number" && Number.isFinite(confidenceScore);

  if (!status && !resolvedLabel && !hasConfidence && !overconfident) {
    return null;
  }

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {status ? (
        <span
          className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${VERIFICATION_STYLES[status].classes}`}
        >
          {VERIFICATION_STYLES[status].text}
        </span>
      ) : null}

      {resolvedLabel ? (
        <span
          className={`tabular-nums inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${STRENGTH_STYLES[resolvedLabel]}`}
        >
          {`Evidence: ${resolvedLabel}`}
          {hasStrength ? ` (${strength.toFixed(2)})` : ""}
        </span>
      ) : null}

      {hasConfidence ? (
        <span className="tabular-nums inline-flex items-center rounded-full border border-slate-300 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-800">
          {`Model conf. ${confidenceScore.toFixed(2)} (self-reported)`}
        </span>
      ) : null}

      {overconfident ? (
        <span className="inline-flex items-center rounded-full border border-amber-400 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-950">
          ⚠ Model confidence exceeds deterministic evidence
        </span>
      ) : null}
    </div>
  );
}
