import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { StrictMode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ByokProvider } from "../lib/byok";
import type { RunDetail } from "../lib/schemas";
import Gate from "../pages/Gate";
import Progress from "../pages/Progress";
import Setup from "../pages/Setup";

function makeBaseRunDetail(overrides: Partial<RunDetail> = {}): RunDetail {
  return {
    run_id: "run_phase6_01",
    mode: "live",
    scenario_id: null,
    state: "FAILED",
    chaos_enabled: false,
    error_message: "All target URLs failed during ingestion.",
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:05Z",
    expires_at: "2026-12-17T10:00:00Z",
    inputs: {
      positioning: {
        product_name: "Tallyflow",
        positioning: "Async Slack check-ins turned into client reports.",
        icp: "Remote digital agencies (10-50 people)",
        key_differentiator: "Flat €49/mo agency pricing",
      },
      competitor_name: "Checkwise",
      urls: ["https://spa.example/pricing"],
      baseline_source: "stored",
      scenario_id: null,
    },
    snapshots: [],
    diff: {
      raw_changed_blocks: 0,
      threshold: 0.45,
      short_circuit: false,
      noise_report: { suppressed_count: 0, by_rule: {} },
      chunks: [],
      material_chunk_ids: [],
      uncovered_chunk_ids: [],
      overflow_chunk_ids: [],
      unclassified_chunk_ids: [],
    },
    signals: [],
    decisions: [],
    drafts: [],
    founder_to_confirm: [],
    llm_calls: [],
    frugality: {
      naive_tokens_clean: 0,
      naive_tokens_raw_html: 0,
      diff_prompt_tokens_est: 0,
      saved_pct_clean: 0,
      saved_pct_raw: 0,
    },
    telemetry: {
      successful_calls: 0,
      total_attempts: 0,
      prompt_tokens: 0,
      completion_tokens: 0,
      reasoning_tokens: 0,
      cost_eur: 0,
    },
    cognitive_metrics: {
      signals_total: 0,
      gut_final_changed: 0,
      gut_skipped: 0,
      overrides: 0,
      unverified_overrides: 0,
      mean_time_per_signal_ms: 0,
      verdict_mix: {},
    },
    events: [],
    ...overrides,
  };
}

function renderWithProviders(initialEntry: string) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ByokProvider>
        <MemoryRouter initialEntries={[initialEntry]}>
          <Routes>
            <Route path="/" element={<Setup />} />
            <Route path="/run/:id" element={<Progress />} />
            <Route path="/run/:id/gate" element={<Gate />} />
          </Routes>
        </MemoryRouter>
      </ByokProvider>
    </QueryClientProvider>,
  );
}

function fillValidSetupForm(url = "https://competitor.example/pricing") {
  fireEvent.change(screen.getByLabelText(/Your product name/i), {
    target: { value: "Tallyflow" },
  });
  fireEvent.change(screen.getByLabelText(/Competitor name/i), {
    target: { value: "Checkwise" },
  });
  fireEvent.change(screen.getByLabelText(/Positioning \(2–3 sentences\)/i), {
    target: {
      value: "Async Slack check-ins turned into weekly client reports.",
    },
  });
  fireEvent.change(screen.getByLabelText(/ICP \(ideal customer profile\)/i), {
    target: { value: "Remote digital agencies (10-50 people)" },
  });
  fireEvent.change(screen.getByLabelText(/Key differentiator/i), {
    target: { value: "Flat €49/mo agency pricing" },
  });
  fireEvent.change(screen.getByLabelText(/Public URL 1/i), {
    target: { value: url },
  });
}

beforeEach(() => {
  if (typeof globalThis.ResizeObserver === "undefined") {
    vi.stubGlobal(
      "ResizeObserver",
      class ResizeObserver {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
  }
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Phase 6 Setup Paste mode & Wayback guard", () => {
  it("disables Wayback option, tracks UTF-8 bytes up to 200 KB, blocks >200 KB / empty paste, and omits blank T0", async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input.toString();
        if (url.endsWith("/api/demo/scenarios")) {
          return new Response(JSON.stringify({ scenarios: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/runs") && init?.method === "POST") {
          return new Response(
            JSON.stringify({ run_id: "run_paste_01", state: "CREATED" }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(JSON.stringify({ detail: "Not found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        });
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    renderWithProviders("/");

    // Wayback radio must be disabled and clearly labeled as Phase 7 (P1)
    const waybackRadio = screen.getByRole("radio", { name: /Wayback Archive/i });
    expect(waybackRadio).toBeDisabled();
    expect(screen.getAllByText(/Scheduled for Phase 7 \(P1\)/i).length).toBeGreaterThan(0);

    // Switch to Paste mode
    const pasteRadio = screen.getByRole("radio", { name: /Paste HTML \/ Text/i });
    fireEvent.click(pasteRadio);

    const t1Textarea = screen.getByLabelText(/T-1 baseline \(URL 1\)/i);
    const t0Textarea = screen.getByLabelText(/T0 current \(optional, URL 1\)/i);

    fillValidSetupForm("https://competitor.example/pricing");

    // 1. Empty paste fields must block submission
    fireEvent.click(screen.getByRole("button", { name: /Run RivalDiff/i }));
    expect(
      screen.getByText(/Paste at least one T-1 baseline or T0 snapshot/i),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.filter(([u]) => String(u).endsWith("/api/runs")),
    ).toHaveLength(0);

    // 2. Multi-byte UTF-8 byte counter check: "€" is 3 UTF-8 bytes
    const overLimitText = "€".repeat(68_300); // 204,900 bytes > 204,800 bytes
    fireEvent.change(t1Textarea, { target: { value: overLimitText } });
    expect(screen.getByText(/204,900 \/ 204,800 B \(200 KB\)/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Exceeds 200 KB \(204,800 bytes\) limit/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Run RivalDiff/i }));
    expect(
      screen.getByText(/Pasted snapshot exceeds 200 KB limit/i),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.filter(([u]) => String(u).endsWith("/api/runs")),
    ).toHaveLength(0);

    // 3. Valid T-1 with whitespace-only T0 omits `t0` from payload
    fireEvent.change(t1Textarea, {
      target: { value: "<h2>Pricing</h2><p>Team €8/mo</p>" },
    });
    fireEvent.change(t0Textarea, { target: { value: "   \n  " } });

    fireEvent.click(screen.getByRole("button", { name: /Run RivalDiff/i }));

    await waitFor(() => {
      const postCall = fetchMock.mock.calls.find(
        ([u, init]) =>
          String(u).endsWith("/api/runs") && init?.method === "POST",
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(String(postCall?.[1]?.body)) as {
        baseline_source: string;
        pasted: Record<string, { t_minus_1?: string; t0?: string }>;
      };
      expect(body.baseline_source).toBe("pasted");
      expect(body.pasted["https://competitor.example/pricing"]).toEqual({
        t_minus_1: "<h2>Pricing</h2><p>Team €8/mo</p>",
      });
      expect(body.pasted["https://competitor.example/pricing"].t0).toBeUndefined();
    });
  });

  it("keeps multi-URL pasted fields synchronized under React StrictMode when adding and removing URLs", async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input.toString();
        if (url.endsWith("/api/demo/scenarios")) {
          return new Response(JSON.stringify({ scenarios: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/runs") && init?.method === "POST") {
          return new Response(
            JSON.stringify({ run_id: "run_strict_01", state: "CREATED" }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(JSON.stringify({ detail: "Not found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        });
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <StrictMode>
        <QueryClientProvider client={queryClient}>
          <ByokProvider>
            <MemoryRouter initialEntries={["/"]}>
              <Routes>
                <Route path="/" element={<Setup />} />
                <Route path="/run/:id" element={<h1>Progress</h1>} />
              </Routes>
            </MemoryRouter>
          </ByokProvider>
        </QueryClientProvider>
      </StrictMode>,
    );

    fireEvent.click(screen.getByRole("radio", { name: /Paste HTML \/ Text/i }));
    fillValidSetupForm("https://competitor.example/one");

    fireEvent.change(screen.getByLabelText(/T-1 baseline \(URL 1\)/i), {
      target: { value: "Baseline One" },
    });

    // Add URL 2 & URL 3 under StrictMode
    fireEvent.click(screen.getByRole("button", { name: /\+ Add URL/i }));
    fireEvent.change(screen.getByLabelText(/Public URL 2/i), {
      target: { value: "https://competitor.example/two" },
    });
    fireEvent.change(screen.getByLabelText(/T-1 baseline \(URL 2\)/i), {
      target: { value: "Baseline Two" },
    });

    fireEvent.click(screen.getByRole("button", { name: /\+ Add URL/i }));
    fireEvent.change(screen.getByLabelText(/Public URL 3/i), {
      target: { value: "https://competitor.example/three" },
    });
    fireEvent.change(screen.getByLabelText(/T-1 baseline \(URL 3\)/i), {
      target: { value: "Baseline Three" },
    });

    // Remove URL 2: URL 3 must shift cleanly to slot 2 with its matching pasted text
    fireEvent.click(screen.getByRole("button", { name: /Remove URL 2/i }));

    expect(
      (screen.getByLabelText(/Public URL 2/i) as HTMLInputElement).value,
    ).toBe("https://competitor.example/three");
    expect(
      (screen.getByLabelText(/T-1 baseline \(URL 2\)/i) as HTMLTextAreaElement)
        .value,
    ).toBe("Baseline Three");
    expect(screen.queryByLabelText(/Public URL 3/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Run RivalDiff/i }));

    await waitFor(() => {
      const postCall = fetchMock.mock.calls.find(
        ([u, init]) =>
          String(u).endsWith("/api/runs") && init?.method === "POST",
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(String(postCall?.[1]?.body)) as {
        urls: string[];
        pasted: Record<string, { t_minus_1?: string; t0?: string }>;
      };
      expect(body.urls).toEqual([
        "https://competitor.example/one",
        "https://competitor.example/three",
      ]);
      expect(body.pasted).toEqual({
        "https://competitor.example/one": { t_minus_1: "Baseline One" },
        "https://competitor.example/three": { t_minus_1: "Baseline Three" },
      });
    });
  });
});

describe("Phase 6 Progress ingest diagnostics & Switch to Paste mode", () => {
  it("surfaces low_content, bot_wall, robots_blocked, ingest_errors, language chip, and pre-fills Setup via Switch to Paste mode", async () => {
    const failedRun = makeBaseRunDetail({
      run_id: "run_fail_p6",
      state: "FAILED",
      inputs: {
        positioning: {
          product_name: "Tallyflow",
          positioning: "Async Slack check-ins turned into client reports.",
          icp: "Remote digital agencies (10-50 people)",
          key_differentiator: "Flat €49/mo agency pricing",
        },
        competitor_name: "Checkwise",
        urls: [
          "https://spa.example/pricing",
          "https://walled.example/pricing",
          "https://blocked.example/pricing",
        ],
        baseline_source: "stored",
        scenario_id: null,
      },
      diff: {
        raw_changed_blocks: 0,
        threshold: 0.45,
        short_circuit: false,
        noise_report: { suppressed_count: 0, by_rule: {} },
        chunks: [],
        material_chunk_ids: [],
        uncovered_chunk_ids: [],
        overflow_chunk_ids: [],
        unclassified_chunk_ids: [],
        non_english_langs: { "https://spa.example/pricing": "de" },
        low_content_urls: ["https://spa.example/pricing"],
        bot_wall_urls: ["https://walled.example/pricing"],
        robots_blocked_urls: ["https://blocked.example/pricing"],
        ingest_errors: [
          {
            url: "https://spa.example/pricing",
            code: "LOW_CONTENT",
            message: "Page rendered fewer than 8 blocks.",
          },
          {
            url: "https://walled.example/pricing",
            code: "BOT_WALL",
            message: "Cloudflare challenge detected.",
          },
          {
            url: "https://blocked.example/pricing",
            code: "ROBOTS_DISALLOWED",
            message: "Disallowed by robots.txt.",
          },
        ],
      },
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input.toString();
        if (url.endsWith("/api/runs/run_fail_p6")) {
          return new Response(JSON.stringify(failedRun), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/demo/scenarios")) {
          return new Response(JSON.stringify({ scenarios: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify({ detail: "Not found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );

    renderWithProviders("/run/run_fail_p6");

    await screen.findByText(/Live fetch blocked — paste page text instead/i);

    expect(
      screen.getByText(/This page renders with JavaScript\. Paste its text instead\./i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/This site blocks automated access\. Paste the text instead\./i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/This site's robots\.txt does not allow automated access/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Language: de — keyword detection limited/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Page rendered fewer than 8 blocks\./i),
    ).toBeInTheDocument();

    // Clicking "Switch to Paste mode" navigates to Setup with pre-filled inputs
    fireEvent.click(
      screen.getByRole("button", { name: /Switch to Paste mode/i }),
    );

    await screen.findByRole("heading", {
      name: /Know what changed\. Decide what it means\./i,
    });
    expect(
      (screen.getByLabelText(/Your product name/i) as HTMLInputElement).value,
    ).toBe("Tallyflow");
    expect(
      (screen.getByLabelText(/Competitor name/i) as HTMLInputElement).value,
    ).toBe("Checkwise");
    expect(
      (screen.getByLabelText(/Public URL 1/i) as HTMLInputElement).value,
    ).toBe("https://spa.example/pricing");
    expect(
      screen.getByRole("radio", { name: /Paste HTML \/ Text/i }),
    ).toHaveAttribute("aria-checked", "true");
    expect(
      screen.getByLabelText(/T-1 baseline \(URL 1\)/i),
    ).toBeInTheDocument();
  });
});

describe("Phase 6 Gate redesign banner, promo chip, and language chip", () => {
  it("renders >40 chunk redesign banner, Possible promo chip on active signal & overflow chunk, and Language warning chip", async () => {
    const manyIds = Array.from({ length: 42 }, (_, idx) => `c${idx + 1}`);
    const gateRun = makeBaseRunDetail({
      run_id: "run_gate_p6",
      state: "AWAITING_HUMAN_REVIEW",
      diff: {
        raw_changed_blocks: 45,
        threshold: 0.45,
        short_circuit: false,
        noise_report: { suppressed_count: 3, by_rule: { N01: 3 } },
        chunks: [
          {
            chunk_id: "c1",
            url: "https://checkwise.example/de/pricing",
            section_label: "Pricing > Starter",
            kind: "price",
            op: "modified",
            before_text: "Starter — €5/mo",
            after_text: "Limited time promo: Starter — €3/mo",
            score: 0.9,
            numeric_delta: true,
            keyword_delta: true,
            keywords_added: ["promo"],
            keywords_removed: [],
            material: true,
          },
          {
            chunk_id: "c25",
            url: "https://checkwise.example/de/pricing",
            section_label: "Pricing > Enterprise",
            kind: "paragraph",
            op: "modified",
            before_text: "Enterprise annual plan",
            after_text: "Black Friday offer ends soon",
            score: 0.65,
            numeric_delta: false,
            keyword_delta: true,
            keywords_added: ["offer ends"],
            keywords_removed: [],
            material: true,
          },
        ],
        material_chunk_ids: manyIds,
        uncovered_chunk_ids: [],
        overflow_chunk_ids: ["c25"],
        unclassified_chunk_ids: [],
        redesign_warning: true,
        promo_chunk_ids: ["c1", "c25"],
        non_english_langs: {
          "https://checkwise.example/de/pricing": "de",
        },
      },
      signals: [
        {
          signal_id: "sig_01",
          llm: {
            chunk_ids: ["c1"],
            quote_chunk_id: "c1",
            change_type: "pricing_shift",
            severity_estimate: "medium",
            headline: "Limited time promo on Starter tier",
            before_quote: "Starter — €5/mo",
            after_quote: "Limited time promo: Starter — €3/mo",
            source_url: "https://checkwise.example/de/pricing",
            section_label: "Pricing > Starter",
            reasoning: "Starter plan dropped temporarily with promo copy.",
            confidence_score: 0.72,
            counter_interpretation: {
              why_you_might_ignore_this: "Promotional pricing often expires.",
              alternative_explanation: "temporary_promotion",
              evidence_that_would_confirm: "Re-check pricing after 14 days.",
            },
          },
          source_url: "https://checkwise.example/de/pricing",
          section_label: "Pricing > Starter",
          before_verification: "verified_exact",
          after_verification: "verified_exact",
          grounded: true,
          evidence_strength: 0.85,
          evidence_label: "strong",
          overconfident: false,
          provider: "groq_gpt_oss_120b",
          model: "openai/gpt-oss-120b",
          replayed: false,
          founder_created: false,
          chunk_ids: ["c1"],
        },
      ],
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input.toString();
        if (url.endsWith("/api/runs/run_gate_p6")) {
          return new Response(JSON.stringify(gateRun), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify({ detail: "Not found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );

    renderWithProviders("/run/run_gate_p6/gate");

    await screen.findByText(/STEP A · Evidence first/i);

    expect(
      screen.getByText(
        /Redesign detected \(>40 material changes\) — AI analyzed the top 24 chunks by materiality; remaining chunks appear under 'Not analyzed by AI' for manual review\./i,
      ),
    ).toBeInTheDocument();

    expect(
      screen.getByText(/Language: de — keyword detection limited/i),
    ).toBeInTheDocument();

    // Both active signal (c1) and sidebar overflow chunk (c25) show "Possible promo"
    const promoChips = screen.getAllByText(/^Possible promo$/i);
    expect(promoChips).toHaveLength(2);
  });
});
