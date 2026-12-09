import * as Dialog from "@radix-ui/react-dialog";
import { useState, type FormEvent } from "react";
import { useByok } from "../lib/byok";
import type { ByokProvider } from "../lib/schemas";

interface ProviderOption {
  value: ByokProvider;
  label: string;
  shortLabel: string;
  keyUrl: string;
  keyLinkText: string;
}

const PROVIDER_OPTIONS: readonly ProviderOption[] = [
  {
    value: "groq",
    label: "Groq (free tier)",
    shortLabel: "Groq",
    keyUrl: "https://console.groq.com/keys",
    keyLinkText: "Get a free Groq key (console.groq.com/keys)",
  },
  {
    value: "gemini",
    label: "Google Gemini (AI Studio free tier)",
    shortLabel: "Gemini",
    keyUrl: "https://aistudio.google.com/apikey",
    keyLinkText: "Get a free Gemini key (aistudio.google.com/apikey)",
  },
  {
    value: "openrouter",
    label: "OpenRouter (:free models)",
    shortLabel: "OpenRouter",
    keyUrl: "https://openrouter.ai/keys",
    keyLinkText: "Get a free OpenRouter key (openrouter.ai/keys)",
  },
];

function KeyIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <circle cx="8" cy="15" r="4" stroke="currentColor" strokeWidth="1.75" />
      <path
        d="M11 12l9-9m-3 3l2 2m-4 0l2 2"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export interface ByokModalProps {
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  hideTrigger?: boolean;
  triggerLabel?: string;
  triggerClassName?: string;
}

export function ByokModal({
  open,
  onOpenChange,
  hideTrigger = false,
  triggerLabel,
  triggerClassName,
}: ByokModalProps) {
  const { provider, apiKey, hasByok, setByok, clearByok } = useByok();

  const [internalOpen, setInternalOpen] = useState(false);
  const [selectedProvider, setSelectedProvider] = useState<ByokProvider>(
    provider ?? "groq",
  );
  const [keyInput, setKeyInput] = useState(apiKey);
  const [validationError, setValidationError] = useState<string | null>(null);

  const isControlled = open !== undefined;
  const resolvedOpen = isControlled ? open : internalOpen;

  const handleOpenChange = (nextOpen: boolean) => {
    if (nextOpen) {
      setSelectedProvider(provider ?? "groq");
      setKeyInput(apiKey);
      setValidationError(null);
    }
    if (!isControlled) {
      setInternalOpen(nextOpen);
    }
    onOpenChange?.(nextOpen);
  };

  const activeProviderMeta = PROVIDER_OPTIONS.find(
    (item) => item.value === provider,
  );

  const handleSave = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = keyInput.trim();
    if (!trimmed) {
      setValidationError("Paste a non-empty API key before saving.");
      return;
    }
    setByok(selectedProvider, trimmed);
    setValidationError(null);
    handleOpenChange(false);
  };

  const handleClear = () => {
    clearByok();
    setKeyInput("");
    setValidationError(null);
    handleOpenChange(false);
  };

  const defaultTriggerText =
    hasByok && activeProviderMeta
      ? `BYOK: ${activeProviderMeta.shortLabel} ✓`
      : (triggerLabel ?? "Add free API key (BYOK)");

  const defaultTriggerAriaLabel =
    hasByok && activeProviderMeta
      ? `Add free API key (BYOK) — active: ${activeProviderMeta.shortLabel}`
      : "Add free API key (BYOK)";

  const defaultButtonStyle = hasByok
    ? "inline-flex items-center gap-1.5 rounded-lg border border-teal-300 bg-teal-50 px-3 py-1.5 text-xs font-medium text-teal-900 transition-colors hover:bg-teal-100"
    : "inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 transition-colors hover:bg-slate-50";

  return (
    <Dialog.Root open={resolvedOpen} onOpenChange={handleOpenChange}>
      {!hideTrigger && (
        <Dialog.Trigger asChild>
          <button
            type="button"
            aria-label={defaultTriggerAriaLabel}
            className={triggerClassName ?? defaultButtonStyle}
          >
            <KeyIcon />
            <span>{defaultTriggerText}</span>
          </button>
        </Dialog.Trigger>
      )}

      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-slate-950/40 backdrop-blur-[1px]" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-slate-200 bg-white p-6 text-slate-900 shadow-xl focus:outline-none">
          <div className="flex items-start justify-between gap-4">
            <div>
              <Dialog.Title className="text-base font-semibold text-slate-900">
                Add free API key (BYOK)
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-xs leading-5 text-slate-600">
                Optional: use your own free-tier key so requests go directly
                with your quota first.
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="Close BYOK modal"
                className="rounded-md border border-slate-200 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                Close
              </button>
            </Dialog.Close>
          </div>

          <form onSubmit={handleSave} className="mt-4 space-y-4">
            <div>
              <label
                htmlFor="byok-provider-select"
                className="block text-xs font-semibold text-slate-800"
              >
                Provider
              </label>
              <select
                id="byok-provider-select"
                value={selectedProvider}
                onChange={(e) =>
                  setSelectedProvider(e.target.value as ByokProvider)
                }
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-slate-900 focus:outline-none"
              >
                {PROVIDER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="byok-api-key-input"
                className="block text-xs font-semibold text-slate-800"
              >
                API key
              </label>
              <input
                id="byok-api-key-input"
                type="password"
                autoComplete="off"
                spellCheck={false}
                value={keyInput}
                onChange={(e) => {
                  setKeyInput(e.target.value);
                  if (validationError) {
                    setValidationError(null);
                  }
                }}
                placeholder="Paste your free-tier API key"
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
              />
              {validationError && (
                <p
                  role="alert"
                  className="mt-1.5 text-xs font-medium text-rose-700"
                >
                  {validationError}
                </p>
              )}
            </div>

            <div className="rounded-lg border border-teal-200 bg-teal-50 p-3 text-xs leading-5 text-teal-950">
              Your key stays in this browser tab&apos;s memory and is sent only
              with your own requests over HTTPS. It is never stored or logged.
              Closing the tab forgets it.
            </div>

            <div className="space-y-1.5 rounded-lg border border-slate-200 bg-slate-50 p-3">
              <p className="text-xs font-semibold text-slate-800">
                Free API key pages (no paid tier required)
              </p>
              <ul className="space-y-1 text-xs">
                {PROVIDER_OPTIONS.map((option) => (
                  <li key={option.value}>
                    <a
                      href={option.keyUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-teal-800 underline decoration-teal-300 underline-offset-2 hover:text-teal-950"
                    >
                      {option.keyLinkText}
                    </a>
                  </li>
                ))}
              </ul>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={handleClear}
                disabled={!hasByok}
                className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Clear key
              </button>
              <button
                type="submit"
                className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Save key
              </button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
