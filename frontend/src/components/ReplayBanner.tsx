import { formatRelativeOrIso } from "../lib/format";

export interface ReplayBannerProps {
  visible: boolean;
  recordedAt?: string | null;
  isOfflineStatic?: boolean;
}

export function ReplayBanner({
  visible,
  recordedAt,
  isOfflineStatic = false,
}: ReplayBannerProps) {
  if (!visible) {
    return null;
  }

  return (
    <div
      role="status"
      className="border-b border-amber-300 bg-amber-50 text-amber-950"
    >
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-4 py-2 text-xs sm:px-6">
        <p className="font-medium">
          {isOfflineStatic
            ? "Offline replay — backend unavailable. Showing static S1 replay verified by deterministic guardrails; €0.00 spent now."
            : "Cached Demo Replay — recorded Call #1 output re-verified by deterministic guardrails; €0.00 spent now."}
        </p>
        {recordedAt ? (
          <span className="rounded border border-amber-300 bg-amber-100/80 px-2 py-0.5 font-mono text-[11px] font-medium text-amber-950">
            {`Recorded ${formatRelativeOrIso(recordedAt)}`}
          </span>
        ) : null}
      </div>
    </div>
  );
}
