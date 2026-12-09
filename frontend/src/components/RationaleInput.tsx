import { countWords, partialRatio } from "../lib/format";
import { GENERIC_RATIONALES } from "../lib/schemas";

function validateRationale(
  rationale: string,
  aiText = "",
  founderCreated = false,
): string | null {
  const len = rationale.length;
  if (len > 280) {
    return "Keep rationale within 280 characters.";
  }

  const trimmed = rationale.trim();
  const words = countWords(rationale);
  if (len < 20 || words < 5 || GENERIC_RATIONALES.has(trimmed.toLowerCase())) {
    return "Explain your reasoning in one real sentence (5+ words, 20–280 characters).";
  }

  const trimmedAi = aiText.trim();
  if (!founderCreated && trimmedAi.length > 0 && partialRatio(rationale, trimmedAi) >= 85) {
    return "Use your own words: why does this fit your buyers?";
  }

  return null;
}

export interface RationaleInputProps {
  value: string;
  onChange: (value: string) => void;
  aiText?: string;
  founderCreated?: boolean;
  disabled?: boolean;
  showValidation?: boolean;
  serverError?: string | null;
}

export function RationaleInput({
  value,
  onChange,
  aiText = "",
  founderCreated = false,
  disabled = false,
  showValidation = false,
  serverError = null,
}: RationaleInputProps) {
  const wordCount = countWords(value);
  const inlineError = validateRationale(value, aiText, founderCreated);
  const shouldDisplayInlineError =
    (showValidation || value.length > 0) && inlineError !== null;
  const displayedError = serverError || (shouldDisplayInlineError ? inlineError : null);
  const isOverLimit = value.length > 280;

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <label
          htmlFor="gate-rationale-input"
          className="text-xs font-semibold uppercase tracking-wide text-slate-800"
        >
          Why does this fit your strategy and buyers? (required)
        </label>
        <div className="tabular-nums flex items-center gap-2 text-xs text-slate-600">
          <span>{`${wordCount} ${wordCount === 1 ? "word" : "words"}`}</span>
          <span aria-hidden="true">·</span>
          <span className={isOverLimit ? "font-semibold text-rose-700" : ""}>
            {`${value.length}/280`}
          </span>
        </div>
      </div>

      <textarea
        id="gate-rationale-input"
        rows={3}
        disabled={disabled}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="Explain in one clear sentence why this change matters—or doesn't—for your ICP and positioning."
        aria-invalid={displayedError ? "true" : undefined}
        aria-describedby="gate-rationale-privacy"
        className={`w-full rounded-lg border bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 ${
          displayedError
            ? "border-rose-400 focus:border-rose-600 focus:ring-rose-200"
            : "border-slate-300 focus:border-slate-900 focus:ring-slate-200"
        } disabled:cursor-not-allowed disabled:bg-slate-100`}
      />

      {displayedError ? (
        <p role="alert" className="text-xs font-medium text-rose-700">
          {displayedError}
        </p>
      ) : null}

      <p
        id="gate-rationale-privacy"
        className="text-xs font-medium text-slate-600"
      >
        Sent to a free-tier LLM. Don&apos;t include confidential data.
      </p>
    </div>
  );
}
