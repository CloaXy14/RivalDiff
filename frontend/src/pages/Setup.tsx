import * as RadioGroup from "@radix-ui/react-radio-group";
import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { TALLYFLOW_DEMO_POSITIONING } from "../content/stances";
import { ApiError, createRun, fetchDemoScenarios } from "../lib/api";
import { useByok } from "../lib/byok";
import {
  FounderPositioningSchema,
  type BaselineSource,
  type DemoScenarioMeta,
} from "../lib/schemas";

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
}> = [
  {
    value: "stored",
    label: "Saved from my last run",
    detail: "Compares against the most recent stored baseline snapshot for each URL.",
  },
  {
    value: "wayback",
    label: "Wayback Archive",
    detail: "Looks up the nearest prior Internet Archive snapshot as T-1.",
  },
  {
    value: "pasted",
    label: "Paste HTML",
    detail: "Manual pasted HTML baseline (full live paste ingestion scheduled for Phase 6).",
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

export default function Setup() {
  const navigate = useNavigate();
  const { getHeaders } = useByok();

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

  const [productName, setProductName] = useState("");
  const [positioning, setPositioning] = useState("");
  const [icp, setIcp] = useState("");
  const [keyDifferentiator, setKeyDifferentiator] = useState("");
  const [competitorName, setCompetitorName] = useState("");
  const [urls, setUrls] = useState<string[]>([""]);
  const [baselineSource, setBaselineSource] =
    useState<BaselineSource>("stored");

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
    setUrls(scenario.urls.length > 0 ? [...scenario.urls] : [""]);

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
    setUrls((prev) => prev.map((u, idx) => (idx === index ? nextValue : u)));
  };

  const handleAddUrl = () => {
    setUrls((prev) => (prev.length < 3 ? [...prev, ""] : prev));
  };

  const handleRemoveUrl = (index: number) => {
    setUrls((prev) =>
      prev.length > 1 ? prev.filter((_, idx) => idx !== index) : prev,
    );
  };

  const handleLiveSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);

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

    const cleanedUrls = urls.map((u) => u.trim()).filter(Boolean);
    if (cleanedUrls.length < 1 || cleanedUrls.length > 3) {
      setFormError("Provide between 1 and 3 public competitor URLs.");
      return;
    }
    const invalidUrl = cleanedUrls.find((u) => !isValidHttpUrl(u));
    if (invalidUrl) {
      setFormError(`Invalid public URL (must use http or https): ${invalidUrl}`);
      return;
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
              {urls.length < 3 && (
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
              {urls.map((urlValue, index) => (
                <div key={`url-row-${index}`} className="flex items-center gap-2">
                  <input
                    type="url"
                    aria-label={`Public URL ${index + 1}`}
                    value={urlValue}
                    onChange={(e) => handleUrlChange(index, e.target.value)}
                    placeholder="https://competitor.example/pricing"
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-xs text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
                  />
                  {urls.length > 1 && (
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
              onValueChange={(val) => setBaselineSource(val as BaselineSource)}
              aria-label="Baseline source"
              className="mt-2 grid gap-2 sm:grid-cols-3"
            >
              {BASELINE_OPTIONS.map((opt) => (
                <label
                  key={opt.value}
                  className={`flex cursor-pointer items-start gap-2.5 rounded-lg border p-3 text-xs transition-colors ${
                    baselineSource === opt.value
                      ? "border-slate-900 bg-slate-50"
                      : "border-slate-200 bg-white hover:bg-slate-50"
                  }`}
                >
                  <RadioGroup.Item
                    value={opt.value}
                    className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-slate-400 bg-white data-[state=checked]:border-slate-900"
                  >
                    <RadioGroup.Indicator className="h-2 w-2 rounded-full bg-slate-900" />
                  </RadioGroup.Item>
                  <span>
                    <span className="block font-semibold text-slate-900">
                      {opt.label}
                    </span>
                    <span className="mt-0.5 block text-[11px] leading-4 text-slate-600">
                      {opt.detail}
                    </span>
                  </span>
                </label>
              ))}
            </RadioGroup.Root>
          </div>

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
