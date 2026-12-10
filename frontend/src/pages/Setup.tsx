import * as RadioGroup from "@radix-ui/react-radio-group";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { TALLYFLOW_DEMO_POSITIONING } from "../content/stances";
import { ApiError, createRun, fetchDemoScenarios } from "../lib/api";
import { useByok } from "../lib/byok";
import {
  FounderPositioningSchema,
  type BaselineSource,
  type DemoScenarioMeta,
  type PastedUrlSnapshots,
} from "../lib/schemas";

export const MAX_PASTED_BYTES = 200 * 1024; // 204,800 bytes UTF-8 per pasted field

export interface SetupLocationState {
  productName?: string;
  positioning?: string;
  icp?: string;
  keyDifferentiator?: string;
  competitorName?: string;
  urls?: string[];
  baselineSource?: BaselineSource;
}

interface UrlEntry {
  url: string;
  t_minus_1: string;
  t0: string;
}

const UTF8_ENCODER = new TextEncoder();

function countUtf8Bytes(value: string): number {
  return UTF8_ENCODER.encode(value).length;
}

const FALLBACK_SCENARIOS: readonly DemoScenarioMeta[] = [
  {
    id: "s1_pricing_overhaul",
    title: "Pricing tier overhaul",
    description:
      "Checkwise raises per-seat prices, shrinks Free, adds Starter, and launches beta AI client reports.",
    competitor_name: "Checkwise",
    urls: ["https://checkwise.example/pricing"],
  },
  {
    id: "s2_enterprise_pivot",
    title: "Freemium removal and enterprise pivot",
    description:
      "Cadenza HQ drops Free, raises Pro with a 10-seat minimum, and pivots its homepage to enterprise.",
    competitor_name: "Cadenza HQ",
    urls: ["https://cadenzahq.example/", "https://cadenzahq.example/pricing"],
  },
  {
    id: "s3_noise_only",
    title: "Noisy non-material change",
    description:
      "Pulsegrid changes in 11 cosmetic places with zero material signal (0-token short-circuit).",
    competitor_name: "Pulsegrid",
    urls: ["https://pulsegrid.example/"],
  },
];

const SCENARIO_SHORT_LABELS: Record<string, string> = {
  s1_pricing_overhaul: "S1",
  s2_enterprise_pivot: "S2",
  s3_noise_only: "S3",
};

const BASELINE_OPTIONS: ReadonlyArray<{
  value: BaselineSource;
  label: string;
  detail: string;
  disabled?: boolean;
  badge?: string;
}> = [
  {
    value: "stored",
    label: "Saved from my last run",
    detail: "Compares against the most recent stored baseline snapshot for each URL.",
  },
  {
    value: "wayback",
    label: "Wayback Archive",
    detail: "Scheduled for Phase 7 (P1) — Internet Archive lookup is not enabled yet.",
    disabled: true,
    badge: "Scheduled for Phase 7 (P1)",
  },
  {
    value: "pasted",
    label: "Paste HTML / Text",
    detail: "Paste T-1 baseline (and optional T0 current) snapshots up to 200 KB per field.",
  },
];

function isValidHttpUrl(raw: string): boolean {
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

function isSetupLocationState(val: unknown): val is SetupLocationState {
  return typeof val === "object" && val !== null && !Array.isArray(val);
}

function normalizePrefillUrls(rawUrls?: string[]): string[] {
  if (!rawUrls || rawUrls.length === 0) {
    return [""];
  }
  const cleaned = rawUrls.slice(0, 3);
  return cleaned.length > 0 ? cleaned : [""];
}

export default function Setup() {
  const navigate = useNavigate();
  const location = useLocation();
  const { getHeaders } = useByok();

  const initialPrefill = isSetupLocationState(location.state)
    ? location.state
    : undefined;

  const { data: demoData } = useQuery({
    queryKey: ["demo-scenarios"],
    queryFn: fetchDemoScenarios,
    retry: false,
    staleTime: 60_000,
  });

  const scenarios =
    demoData?.scenarios && demoData.scenarios.length > 0
      ? demoData.scenarios
      : FALLBACK_SCENARIOS;

  const [chaosEnabled, setChaosEnabled] = useState(false);
  const [replayMode, setReplayMode] = useState(false);

  const [productName, setProductName] = useState(
    () => initialPrefill?.productName ?? "",
  );
  const [positioning, setPositioning] = useState(
    () => initialPrefill?.positioning ?? "",
  );
  const [icp, setIcp] = useState(() => initialPrefill?.icp ?? "");
  const [keyDifferentiator, setKeyDifferentiator] = useState(
    () => initialPrefill?.keyDifferentiator ?? "",
  );
  const [competitorName, setCompetitorName] = useState(
    () => initialPrefill?.competitorName ?? "",
  );
  const [urlEntries, setUrlEntries] = useState<UrlEntry[]>(() =>
    normalizePrefillUrls(initialPrefill?.urls).map((url) => ({
      url,
      t_minus_1: "",
      t0: "",
    })),
  );
  const [baselineSource, setBaselineSource] = useState<BaselineSource>(() =>
    initialPrefill?.baselineSource && initialPrefill.baselineSource !== "wayback"
      ? initialPrefill.baselineSource
      : "stored",
  );

  useEffect(() => {
    if (!isSetupLocationState(location.state)) {
      return;
    }
    const st = location.state;
    if (st.productName !== undefined) setProductName(st.productName);
    if (st.positioning !== undefined) setPositioning(st.positioning);
    if (st.icp !== undefined) setIcp(st.icp);
    if (st.keyDifferentiator !== undefined) {
      setKeyDifferentiator(st.keyDifferentiator);
    }
    if (st.competitorName !== undefined) setCompetitorName(st.competitorName);
    if (st.urls !== undefined) {
      setUrlEntries(
        normalizePrefillUrls(st.urls).map((url) => ({
          url,
          t_minus_1: "",
          t0: "",
        })),
      );
    }
    if (st.baselineSource && st.baselineSource !== "wayback") {
      setBaselineSource(st.baselineSource);
    }
  }, [location.state]);

  const [submittingAction, setSubmittingAction] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const handleLaunchDemo = async (scenario: DemoScenarioMeta) => {
    setFormError(null);
    setSubmittingAction(scenario.id);

    setProductName(TALLYFLOW_DEMO_POSITIONING.product_name);
    setPositioning(TALLYFLOW_DEMO_POSITIONING.positioning);
    setIcp(TALLYFLOW_DEMO_POSITIONING.icp);
    setKeyDifferentiator(TALLYFLOW_DEMO_POSITIONING.key_differentiator);
    setCompetitorName(scenario.competitor_name);
    setUrlEntries(
      (scenario.urls.length > 0 ? scenario.urls : [""]).map((url) => ({
        url,
        t_minus_1: "",
        t0: "",
      })),
    );

    try {
      const created = await createRun(
        {
          mode: replayMode ? "replay" : "demo",
          scenario_id: scenario.id,
          positioning: TALLYFLOW_DEMO_POSITIONING,
          chaos_enabled: replayMode ? false : chaosEnabled,
        },
        getHeaders(),
      );
      navigate(`/run/${created.run_id}`);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to start demo run. Check that the backend is reachable.";
      setFormError(msg);
    } finally {
      setSubmittingAction(null);
    }
  };

  const handleUrlChange = (index: number, nextValue: string) => {
    setUrlEntries((prev) =>
      prev.map((entry, idx) =>
        idx === index ? { ...entry, url: nextValue } : entry,
      ),
    );
  };

  const handleAddUrl = () => {
    setUrlEntries((prev) =>
      prev.length < 3 ? [...prev, { url: "", t_minus_1: "", t0: "" }] : prev,
    );
  };

  const handleRemoveUrl = (index: number) => {
    setUrlEntries((prev) =>
      prev.length > 1 ? prev.filter((_, idx) => idx !== index) : prev,
    );
  };

  const handlePasteFieldChange = (
    index: number,
    field: "t_minus_1" | "t0",
    nextValue: string,
  ) => {
    setUrlEntries((prev) =>
      prev.map((entry, idx) =>
        idx === index ? { ...entry, [field]: nextValue } : entry,
      ),
    );
  };

  const handleLiveSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);

    if (baselineSource === "wayback") {
      setFormError(
        "Wayback baseline is scheduled for Phase 7 (P1); choose Saved or Paste mode.",
      );
      return;
    }

    const parsedPositioning = FounderPositioningSchema.safeParse({
      product_name: productName.trim(),
      positioning: positioning.trim(),
      icp: icp.trim(),
      key_differentiator: keyDifferentiator.trim(),
    });
    if (!parsedPositioning.success) {
      const firstIssue = parsedPositioning.error.issues[0];
      setFormError(
        `${firstIssue.path.join(".") || "Positioning"}: ${firstIssue.message}`,
      );
      return;
    }

    const cleanedCompetitor = competitorName.trim();
    if (!cleanedCompetitor) {
      setFormError("Competitor name is required.");
      return;
    }

    const nonEmptyEntries = urlEntries
      .map((entry) => ({ ...entry, url: entry.url.trim() }))
      .filter((entry) => entry.url.length > 0);
    const cleanedUrls = nonEmptyEntries.map((entry) => entry.url);

    if (cleanedUrls.length < 1 || cleanedUrls.length > 3) {
      setFormError("Provide between 1 and 3 public competitor URLs.");
      return;
    }
    const invalidUrl = cleanedUrls.find((u) => !isValidHttpUrl(u));
    if (invalidUrl) {
      setFormError(`Invalid public URL (must use http or https): ${invalidUrl}`);
      return;
    }

    let pastedPayload: Record<string, PastedUrlSnapshots> | undefined;
    if (baselineSource === "pasted") {
      const nextPasted: Record<string, PastedUrlSnapshots> = {};
      for (const entry of nonEmptyEntries) {
        if (
          countUtf8Bytes(entry.t_minus_1) > MAX_PASTED_BYTES ||
          countUtf8Bytes(entry.t0) > MAX_PASTED_BYTES
        ) {
          setFormError(
            "Pasted snapshot exceeds 200 KB limit (204,800 bytes max per page).",
          );
          return;
        }
        const pastedEntry: PastedUrlSnapshots = {};
        if (entry.t_minus_1.trim().length > 0) {
          pastedEntry.t_minus_1 = entry.t_minus_1;
        }
        if (entry.t0.trim().length > 0) {
          pastedEntry.t0 = entry.t0;
        }
        if (
          pastedEntry.t_minus_1 !== undefined ||
          pastedEntry.t0 !== undefined
        ) {
          nextPasted[entry.url] = pastedEntry;
        }
      }

      if (Object.keys(nextPasted).length === 0) {
        setFormError(
          "Paste at least one T-1 baseline or T0 snapshot before running in Paste mode.",
        );
        return;
      }
      pastedPayload = nextPasted;
    }

    setSubmittingAction("live");
    try {
      const created = await createRun(
        {
          mode: "live",
          positioning: parsedPositioning.data,
          competitor_name: cleanedCompetitor,
          urls: cleanedUrls,
          baseline_source: baselineSource,
          ...(pastedPayload ? { pasted: pastedPayload } : {}),
        },
        getHeaders(),
      );
      navigate(`/run/${created.run_id}`);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to create live run. Check that the backend is reachable.";
      setFormError(msg);
    } finally {
      setSubmittingAction(null);
    }
  };

  const isBusy = submittingAction !== null;

  return (
    <section aria-labelledby="setup-heading" className="space-y-8">
      <div className="space-y-3">
        <h1
          id="setup-heading"
          className="text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl"
        >
          Know what changed. Decide what it means.
        </h1>
        <p className="max-w-2xl text-sm leading-6 text-slate-600 sm:text-base">
          Deterministic-first competitor positioning and pricing watchdog.
          Stages 1 and 2 strip boilerplate and noise at zero LLM tokens before
          any signal reaches the Strategic Stance Gate.
        </p>
      </div>

      {formError && (
        <div
          role="alert"
          className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-sm font-medium text-rose-950"
        >
          {formError}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-base font-semibold text-slate-900">
            Try a demo scenario (no setup)
          </h2>
          <span className="text-xs text-slate-600">
            1-click run using fictional founder Tallyflow · €0.00
          </span>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-3">
          {scenarios.map((scenario) => {
            const shortTag = SCENARIO_SHORT_LABELS[scenario.id] ?? "Demo";
            const isStarting = submittingAction === scenario.id;
            return (
              <button
                key={scenario.id}
                type="button"
                disabled={isBusy}
                onClick={() => {
                  void handleLaunchDemo(scenario);
                }}
                className="flex flex-col items-start rounded-xl border border-slate-200 bg-slate-50 p-4 text-left transition-colors hover:border-slate-900 hover:bg-white disabled:cursor-not-allowed disabled:opacity-60"
              >
                <span className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-2 py-0.5 font-mono text-[11px] font-semibold text-white">
                  {`▶ ${shortTag}`}
                </span>
                <span className="mt-2 text-sm font-semibold text-slate-900">
                  {isStarting ? "Starting run…" : scenario.title}
                </span>
                <span className="mt-1 text-xs leading-5 text-slate-600">
                  {scenario.description}
                </span>
              </button>
            );
          })}
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 border-t border-slate-200 pt-4 text-xs text-slate-800">
          <label className="inline-flex cursor-pointer items-center gap-2 font-medium">
            <input
              type="checkbox"
              checked={chaosEnabled}
              disabled={replayMode || isBusy}
              onChange={(e) => setChaosEnabled(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-slate-900 focus:ring-slate-900"
            />
            <span>Simulate Groq rate limit (429)</span>
          </label>

          <label className="inline-flex cursor-pointer items-center gap-2 font-medium">
            <input
              type="checkbox"
              checked={replayMode}
              disabled={isBusy}
              onChange={(e) => setReplayMode(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-slate-900 focus:ring-slate-900"
            />
            <span>Run in Cached Replay mode</span>
          </label>
        </div>
      </div>

      <form
        onSubmit={(e) => {
          void handleLiveSubmit(e);
        }}
        className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6"
      >
        <h2 className="text-base font-semibold text-slate-900">
          Or watch your own competitors
        </h2>
        <p className="mt-1 text-xs text-slate-600">
          Provide your positioning so AI classification scores severity against
          your actual buyers and differentiator.
        </p>

        <div className="mt-5 space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="setup-product-name"
                className="block text-xs font-semibold text-slate-800"
              >
                Your product name
              </label>
              <input
                id="setup-product-name"
                type="text"
                maxLength={120}
                value={productName}
                onChange={(e) => setProductName(e.target.value)}
                placeholder="e.g. Tallyflow"
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="setup-competitor-name"
                className="block text-xs font-semibold text-slate-800"
              >
                Competitor name
              </label>
              <input
                id="setup-competitor-name"
                type="text"
                maxLength={120}
                value={competitorName}
                onChange={(e) => setCompetitorName(e.target.value)}
                placeholder="e.g. Checkwise"
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between gap-2">
              <label
                htmlFor="setup-positioning"
                className="block text-xs font-semibold text-slate-800"
              >
                Positioning (2–3 sentences)
              </label>
              <span className="tabular-nums text-[11px] text-slate-600">
                {`${positioning.length}/600`}
              </span>
            </div>
            <textarea
              id="setup-positioning"
              rows={3}
              maxLength={600}
              value={positioning}
              onChange={(e) => setPositioning(e.target.value)}
              placeholder="Who you serve, what job your product does, and the outcome customers care about."
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <div className="flex items-center justify-between gap-2">
                <label
                  htmlFor="setup-icp"
                  className="block text-xs font-semibold text-slate-800"
                >
                  ICP (ideal customer profile)
                </label>
                <span className="tabular-nums text-[11px] text-slate-600">
                  {`${icp.length}/200`}
                </span>
              </div>
              <input
                id="setup-icp"
                type="text"
                maxLength={200}
                value={icp}
                onChange={(e) => setIcp(e.target.value)}
                placeholder="e.g. Operations leads at 10–50 person remote agencies"
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
              />
            </div>

            <div>
              <div className="flex items-center justify-between gap-2">
                <label
                  htmlFor="setup-differentiator"
                  className="block text-xs font-semibold text-slate-800"
                >
                  Key differentiator
                </label>
                <span className="tabular-nums text-[11px] text-slate-600">
                  {`${keyDifferentiator.length}/200`}
                </span>
              </div>
              <input
                id="setup-differentiator"
                type="text"
                maxLength={200}
                value={keyDifferentiator}
                onChange={(e) => setKeyDifferentiator(e.target.value)}
                placeholder="e.g. Flat €49/mo agency pricing with no per-seat fees"
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-slate-800">
                Public URLs (1–3)
              </span>
              {urlEntries.length < 3 && (
                <button
                  type="button"
                  onClick={handleAddUrl}
                  className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                >
                  + Add URL
                </button>
              )}
            </div>
            <div className="mt-1.5 space-y-2">
              {urlEntries.map((entry, index) => (
                <div key={`url-row-${index}`} className="flex items-center gap-2">
                  <input
                    type="url"
                    aria-label={`Public URL ${index + 1}`}
                    value={entry.url}
                    onChange={(e) => handleUrlChange(index, e.target.value)}
                    placeholder="https://competitor.example/pricing"
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-xs text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
                  />
                  {urlEntries.length > 1 && (
                    <button
                      type="button"
                      aria-label={`Remove URL ${index + 1}`}
                      onClick={() => handleRemoveUrl(index)}
                      className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-100"
                    >
                      –
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div>
            <span className="block text-xs font-semibold text-slate-800">
              Baseline (T-1)
            </span>
            <RadioGroup.Root
              value={baselineSource}
              onValueChange={(val) => {
                if (val === "wayback") {
                  return;
                }
                setBaselineSource(val as BaselineSource);
              }}
              aria-label="Baseline source"
              className="mt-2 grid gap-2 sm:grid-cols-3"
            >
              {BASELINE_OPTIONS.map((opt) => {
                const isDisabled = Boolean(opt.disabled);
                const isSelected = baselineSource === opt.value;
                return (
                  <label
                    key={opt.value}
                    aria-disabled={isDisabled || undefined}
                    className={`flex items-start gap-2.5 rounded-lg border p-3 text-xs transition-colors ${
                      isDisabled
                        ? "cursor-not-allowed border-slate-200 bg-slate-100/80 opacity-65"
                        : isSelected
                          ? "cursor-pointer border-slate-900 bg-slate-50"
                          : "cursor-pointer border-slate-200 bg-white hover:bg-slate-50"
                    }`}
                  >
                    <RadioGroup.Item
                      value={opt.value}
                      disabled={isDisabled}
                      className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-slate-400 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900 focus:ring-offset-1 disabled:cursor-not-allowed data-[state=checked]:border-slate-900"
                    >
                      <RadioGroup.Indicator className="h-2 w-2 rounded-full bg-slate-900" />
                    </RadioGroup.Item>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-1.5 font-semibold text-slate-900">
                        <span>{opt.label}</span>
                        {opt.badge ? (
                          <span className="inline-flex items-center rounded-full border border-slate-300 bg-white px-2 py-0.5 text-[10px] font-medium text-slate-700">
                            {opt.badge}
                          </span>
                        ) : null}
                      </span>
                      <span className="mt-0.5 block text-[11px] leading-4 text-slate-600">
                        {opt.detail}
                      </span>
                    </span>
                  </label>
                );
              })}
            </RadioGroup.Root>
          </div>

          {baselineSource === "pasted" ? (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <div>
                  <h3 className="text-xs font-semibold text-slate-900">
                    Paste page snapshots (200 KB max per field)
                  </h3>
                  <p className="mt-0.5 text-[11px] leading-4 text-slate-600">
                    Paste T-1 baseline HTML or plain text copied from the page.
                    Leave T0 blank to fetch the current page live.
                  </p>
                </div>
                <span className="text-[11px] font-medium text-slate-600">
                  PII scrubbed automatically before storage
                </span>
              </div>

              <div className="space-y-3">
                {urlEntries.map((pair, index) => {
                  const t1Bytes = countUtf8Bytes(pair.t_minus_1);
                  const t0Bytes = countUtf8Bytes(pair.t0);
                  const t1Over = t1Bytes > MAX_PASTED_BYTES;
                  const t0Over = t0Bytes > MAX_PASTED_BYTES;
                  const t1Near = !t1Over && t1Bytes >= 180 * 1024;
                  const t0Near = !t0Over && t0Bytes >= 180 * 1024;
                  const displayUrl = pair.url.trim() || `URL ${index + 1}`;

                  return (
                    <div
                      key={`paste-panel-${index}`}
                      className="space-y-3 rounded-lg border border-slate-200 bg-white p-3.5"
                    >
                      <div className="flex items-center justify-between gap-2 border-b border-slate-100 pb-2">
                        <span className="truncate font-mono text-xs font-semibold text-slate-800">
                          {displayUrl}
                        </span>
                        <span className="shrink-0 text-[11px] text-slate-600">
                          {`Page ${index + 1}`}
                        </span>
                      </div>

                      <div className="grid gap-3 md:grid-cols-2">
                        <div>
                          <div className="flex items-baseline justify-between gap-2">
                            <label
                              htmlFor={`paste-t1-${index}`}
                              className="block text-xs font-semibold text-slate-800"
                            >
                              {`T-1 baseline (URL ${index + 1})`}
                            </label>
                            <span
                              className={`tabular-nums text-[11px] ${
                                t1Over
                                  ? "font-semibold text-rose-700"
                                  : t1Near
                                    ? "font-medium text-amber-800"
                                    : "text-slate-600"
                              }`}
                            >
                              {`${t1Bytes.toLocaleString("en-US")} / 204,800 B (200 KB)`}
                            </span>
                          </div>
                          <textarea
                            id={`paste-t1-${index}`}
                            rows={4}
                            value={pair.t_minus_1}
                            aria-invalid={t1Over || undefined}
                            onChange={(e) =>
                              handlePasteFieldChange(
                                index,
                                "t_minus_1",
                                e.target.value,
                              )
                            }
                            placeholder="Paste previous HTML or visible page text for T-1…"
                            className={`mt-1.5 w-full rounded-lg border bg-white px-3 py-2 font-mono text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none ${
                              t1Over
                                ? "border-rose-400 focus:border-rose-600"
                                : "border-slate-300 focus:border-slate-900"
                            }`}
                          />
                          {t1Over ? (
                            <p
                              role="alert"
                              className="mt-1 text-[11px] font-medium text-rose-700"
                            >
                              Exceeds 200 KB (204,800 bytes) limit. Trim before
                              running.
                            </p>
                          ) : null}
                        </div>

                        <div>
                          <div className="flex items-baseline justify-between gap-2">
                            <label
                              htmlFor={`paste-t0-${index}`}
                              className="block text-xs font-semibold text-slate-800"
                            >
                              {`T0 current (optional, URL ${index + 1})`}
                            </label>
                            <span
                              className={`tabular-nums text-[11px] ${
                                t0Over
                                  ? "font-semibold text-rose-700"
                                  : t0Near
                                    ? "font-medium text-amber-800"
                                    : "text-slate-600"
                              }`}
                            >
                              {`${t0Bytes.toLocaleString("en-US")} / 204,800 B (200 KB)`}
                            </span>
                          </div>
                          <textarea
                            id={`paste-t0-${index}`}
                            rows={4}
                            value={pair.t0}
                            aria-invalid={t0Over || undefined}
                            onChange={(e) =>
                              handlePasteFieldChange(
                                index,
                                "t0",
                                e.target.value,
                              )
                            }
                            placeholder="Optional: paste current T0 page text, or leave blank to fetch live…"
                            className={`mt-1.5 w-full rounded-lg border bg-white px-3 py-2 font-mono text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none ${
                              t0Over
                                ? "border-rose-400 focus:border-rose-600"
                                : "border-slate-300 focus:border-slate-900"
                            }`}
                          />
                          {t0Over ? (
                            <p
                              role="alert"
                              className="mt-1 text-[11px] font-medium text-rose-700"
                            >
                              Exceeds 200 KB (204,800 bytes) limit. Trim before
                              running.
                            </p>
                          ) : null}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-200 pt-4">
            <p className="max-w-xl text-xs leading-5 text-slate-600">
              Only public product/pricing/changelog pages. We respect robots.txt
              and never collect personal data.
            </p>
            <button
              type="submit"
              disabled={isBusy}
              className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submittingAction === "live"
                ? "Starting…"
                : "Run RivalDiff →"}
            </button>
          </div>
        </div>
      </form>
    </section>
  );
}
