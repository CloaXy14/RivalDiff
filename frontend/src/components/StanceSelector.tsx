import * as RadioGroup from "@radix-ui/react-radio-group";
import { useState } from "react";
import { STANCE_CARDS, STANCE_OPTIONS, type Stance } from "../content/stances";

export interface StanceSelectorProps {
  value: Stance | null;
  onChange: (stance: Stance) => void;
  disabled?: boolean;
  error?: string | null;
}

export function StanceSelector({
  value,
  onChange,
  disabled = false,
  error = null,
}: StanceSelectorProps) {
  const [showAllTradeOffs, setShowAllTradeOffs] = useState(false);
  const selectedDefinition = value ? STANCE_CARDS[value] : null;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span
          id="stance-selector-label"
          className="text-xs font-semibold uppercase tracking-wide text-slate-800"
        >
          Strategic stance (required)
        </span>
        <button
          type="button"
          aria-expanded={showAllTradeOffs}
          onClick={() => setShowAllTradeOffs((prev) => !prev)}
          className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
        >
          [trade-offs]
        </button>
      </div>

      <RadioGroup.Root
        value={value ?? ""}
        onValueChange={(next) => onChange(next as Stance)}
        disabled={disabled}
        aria-labelledby="stance-selector-label"
        className="grid grid-cols-1 gap-2 sm:grid-cols-2"
      >
        {STANCE_OPTIONS.map((option) => {
          const itemId = `stance-option-${option.id}`;
          const isSelected = value === option.id;

          return (
            <label
              key={option.id}
              htmlFor={itemId}
              className={`flex cursor-pointer items-center gap-2.5 rounded-lg border px-3 py-2.5 text-sm transition-colors ${
                disabled ? "cursor-not-allowed opacity-60" : ""
              } ${
                isSelected
                  ? "border-slate-900 bg-slate-900/5 font-semibold text-slate-950"
                  : "border-slate-300 bg-white text-slate-800 hover:bg-slate-50"
              }`}
            >
              <RadioGroup.Item
                id={itemId}
                value={option.id}
                className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-slate-400 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900 focus:ring-offset-1 data-[state=checked]:border-slate-900"
              >
                <RadioGroup.Indicator className="h-2 w-2 rounded-full bg-slate-900" />
              </RadioGroup.Item>
              <span>{option.label}</span>
            </label>
          );
        })}
      </RadioGroup.Root>

      {error ? (
        <p role="alert" className="text-xs font-medium text-rose-700">
          {error}
        </p>
      ) : null}

      {selectedDefinition ? (
        <div
          aria-label={`${selectedDefinition.label} trade-offs`}
          className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs leading-5 text-slate-800"
        >
          <div className="font-semibold text-slate-900">
            {`${selectedDefinition.label} — Trade-off profile`}
          </div>
          <dl className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
            <div>
              <dt className="font-semibold text-emerald-900">Upside</dt>
              <dd className="mt-0.5 text-slate-700">
                {selectedDefinition.upside}
              </dd>
            </div>
            <div>
              <dt className="font-semibold text-rose-900">Downside</dt>
              <dd className="mt-0.5 text-slate-700">
                {selectedDefinition.downside}
              </dd>
            </div>
            <div>
              <dt className="font-semibold text-slate-900">Best when</dt>
              <dd className="mt-0.5 text-slate-700">
                {selectedDefinition.bestWhen}
              </dd>
            </div>
          </dl>
        </div>
      ) : null}

      {showAllTradeOffs ? (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full border-collapse text-left text-xs text-slate-800">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wide text-slate-700">
              <tr>
                <th className="px-3 py-2 font-semibold">Stance</th>
                <th className="px-3 py-2 font-semibold">Upside</th>
                <th className="px-3 py-2 font-semibold">Downside</th>
                <th className="px-3 py-2 font-semibold">Best when</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {STANCE_OPTIONS.map((option) => (
                <tr
                  key={option.id}
                  className={value === option.id ? "bg-slate-50 font-medium" : ""}
                >
                  <td className="px-3 py-2 font-semibold text-slate-900">
                    {option.label}
                  </td>
                  <td className="px-3 py-2">{option.upside}</td>
                  <td className="px-3 py-2">{option.downside}</td>
                  <td className="px-3 py-2">{option.bestWhen}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
