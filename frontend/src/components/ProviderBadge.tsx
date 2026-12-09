export interface ProviderBadgeProps {
  provider: string;
  model: string;
  replayed?: boolean;
  byok?: boolean;
  founderCreated?: boolean;
}

export function ProviderBadge({
  provider,
  model,
  replayed = false,
  byok = false,
  founderCreated = false,
}: ProviderBadgeProps) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <span className="inline-flex items-center rounded-md border border-slate-300 bg-slate-50 px-2 py-0.5 font-mono text-xs font-medium text-slate-800">
        {founderCreated ? "Manual (founder)" : `${provider} · ${model}`}
      </span>

      {replayed ? (
        <span className="inline-flex items-center rounded-md border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-950">
          Replay
        </span>
      ) : null}

      {byok ? (
        <span className="inline-flex items-center rounded-md border border-teal-300 bg-teal-50 px-2 py-0.5 text-xs font-medium text-teal-900">
          BYOK
        </span>
      ) : null}
    </span>
  );
}
