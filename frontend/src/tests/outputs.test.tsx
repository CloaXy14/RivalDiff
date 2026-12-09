import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ByokProvider } from "../lib/byok";
import type { Draft, RunDetail } from "../lib/schemas";
import Outputs from "../pages/Outputs";

function makeDraft(overrides: Partial<Draft> = {}): Draft {
  return {
    id: "draft_01",
    run_id: "run_out_01",
    signal_id: "sig_01",
    kind: "battlecard",
    content: {
      entry: {
        signal_id: "sig_01",
        competitor_move: "Checkwise raised Team per-seat pricing from €8 to €10.",
        stance_applied: "counter_position",
        talk_track: [
          "Per-seat pricing penalizes growing remote agencies.",
          "Tallyflow remains €49/month flat for up to 25 members.",
        ],
        likely_objection: "Annual billing offers a 25% discount.",
        objection_response:
          "Per-seat costs still climb every time an agency adds staff.",
        stance_risk: "Very small two-person shops may spend less per seat.",
      },
      verified_citation: {
        before_quote: "€8 per user / month",
        after_quote: "€10 per user / month",
        source_url: "https://checkwise.example/pricing",
        section_label: "Pricing > Team",
        before_verification: "verified_exact",
        after_verification: "verified_exact",
      },
      founder_verdict: "material_threat",
      founder_stance: "counter_position",
      founder_rationale:
        "Agencies dislike per-seat pricing creep so flat €49 stays compelling.",
      flags: [],
      label: "DRAFT — requires founder review",
      review_status: "pending",
      generator: "llm",
    },
    flags: [],
    review_status: "pending",
    edited_text: null,
    reviewed_at: null,
    generator: "llm",
    ...overrides,
  };
}

function makeOutputsRunDetail(overrides: Partial<RunDetail> = {}): RunDetail {
  return {
    run_id: "run_out_01",
    mode: "demo",
    scenario_id: "s1_pricing_overhaul",
    state: "AWAITING_DRAFT_REVIEW",
    chaos_enabled: false,
    error_message: null,
    created_at: "2026-12-09T10:00:00Z",
    updated_at: "2026-12-09T10:01:00Z",
    expires_at: "2026-12-16T10:00:00Z",
    inputs: {
      positioning: {
        product_name: "Tallyflow",
        positioning: "Async Slack check-ins turned into client reports.",
        icp: "Remote digital agencies (10–50 people)",
        key_differentiator: "Flat €49/mo agency pricing",
      },
      competitor_name: "Checkwise",
      urls: ["https://checkwise.example/pricing"],
      baseline_source: "stored",
      scenario_id: "s1_pricing_overhaul",
    },
    snapshots: [],
    diff: {
      raw_changed_blocks: 3,
      threshold: 0.45,
      short_circuit: false,
      noise_report: { suppressed_count: 1, by_rule: { N01: 1 } },
      chunks: [],
      material_chunk_ids: ["c01"],
      uncovered_chunk_ids: [],
      overflow_chunk_ids: [],
      unclassified_chunk_ids: [],
    },
    signals: [],
    decisions: [],
    drafts: [makeDraft()],
    founder_to_confirm: [],
    llm_calls: [],
    frugality: {
      naive_tokens_clean: 1800,
      naive_tokens_raw_html: 12000,
      diff_prompt_tokens_est: 420,
      saved_pct_clean: 0.766,
      saved_pct_raw: 0.965,
    },
    telemetry: {
      successful_calls: 2,
      total_attempts: 2,
      prompt_tokens: 1050,
      completion_tokens: 320,
      reasoning_tokens: 20,
      cost_eur: 0,
    },
    cognitive_metrics: {
      signals_total: 1,
      gut_final_changed: 0,
      gut_skipped: 0,
      overrides: 0,
      unverified_overrides: 0,
      mean_time_per_signal_ms: 4000,
      verdict_mix: { material_threat: 1 },
    },
    events: [],
    ...overrides,
  };
}

function renderOutputsPage(runId = "run_out_01") {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ByokProvider>
        <MemoryRouter
          initialEntries={[`/run/${runId}/outputs`]}
          future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
        >
          <Routes>
            <Route path="/run/:id/outputs" element={<Outputs />} />
          </Routes>
        </MemoryRouter>
      </ByokProvider>
    </QueryClientProvider>,
  );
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
  vi.useRealTimers();
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Outputs, DraftCard & ColdStartBanner Gate 2 regressions", () => {
  it("disables Accept, Edit, and Reject on DraftCard when run.state is COMPLETED", async () => {
    const completedRun = makeOutputsRunDetail({
      state: "COMPLETED",
      drafts: [
        makeDraft({
          id: "draft_01",
          review_status: "accepted",
          reviewed_at: "2026-12-09T10:02:00Z",
        }),
      ],
    });

    const putRequests: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input.toString();
        const method = init?.method ?? "GET";
        if (method === "PUT") {
          putRequests.push(url);
        }
        if (url.endsWith("/api/runs/run_out_01")) {
          return new Response(JSON.stringify(completedRun), {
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

    renderOutputsPage("run_out_01");

    await waitFor(() => {
      expect(
        screen.getByText(/All drafts reviewed — run completed and ready for export\./i),
      ).toBeInTheDocument();
    });

    expect(
      screen.getByText(/Review locked — run is no longer awaiting draft review/i),
    ).toBeInTheDocument();

    const acceptBtn = screen.getByRole("button", { name: /^Accept$/i });
    const editBtn = screen.getByRole("button", { name: /^Edit$/i });
    const rejectBtn = screen.getByRole("button", { name: /^Reject$/i });

    expect(acceptBtn).toBeDisabled();
    expect(editBtn).toBeDisabled();
    expect(rejectBtn).toBeDisabled();

    fireEvent.click(acceptBtn);
    fireEvent.click(editBtn);
    fireEvent.click(rejectBtn);

    expect(putRequests).toHaveLength(0);
    expect(screen.queryByLabelText(/Edit draft text/i)).not.toBeInTheDocument();
  });

  it("keeps DraftCard inline edit textarea open and preserves edited text when reviewDraft rejects (409)", async () => {
    const pendingRun = makeOutputsRunDetail({
      state: "AWAITING_DRAFT_REVIEW",
      drafts: [makeDraft({ id: "draft_01", review_status: "pending" })],
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input.toString();
        const method = init?.method ?? "GET";
        if (url.endsWith("/api/runs/run_out_01") && method === "GET") {
          return new Response(JSON.stringify(pendingRun), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (
          url.endsWith("/api/runs/run_out_01/drafts/draft_01") &&
          method === "PUT"
        ) {
          return new Response(
            JSON.stringify({
              detail: {
                error: "illegal_transition",
                state: "COMPLETED",
                allowed: [],
                action: "review_draft",
              },
            }),
            {
              status: 409,
              headers: { "Content-Type": "application/json" },
            },
          );
        }
        return new Response(JSON.stringify({ detail: "Not found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );

    renderOutputsPage("run_out_01");

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^Edit$/i })).toBeEnabled();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Edit$/i }));

    const textarea = screen.getByLabelText(/Edit draft text/i) as HTMLTextAreaElement;
    const customText =
      "Updated founder battlecard copy that must stay preserved after a 409 error.";
    fireEvent.change(textarea, { target: { value: customText } });

    fireEvent.click(screen.getByRole("button", { name: /^Save edit$/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/illegal_transition/i);
    });

    const preservedTextarea = screen.getByLabelText(
      /Edit draft text/i,
    ) as HTMLTextAreaElement;
    expect(preservedTextarea).toBeInTheDocument();
    expect(preservedTextarea.value).toBe(customText);
  });

  it("renders ColdStartBanner persistently on deep routes after 600ms and hides once /healthz resolves 200", async () => {
    vi.useFakeTimers();

    let resolveHealthz!: (value: Response) => void;
    const healthzPromise = new Promise<Response>((resolve) => {
      resolveHealthz = resolve;
    });

    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input.toString();
        if (url.endsWith("/healthz")) {
          return healthzPromise;
        }
        return Promise.resolve(
          new Response(JSON.stringify({ detail: "Run not found" }), {
            status: 404,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }),
    );

    window.history.pushState({}, "", "/run/run_123/outputs");
    render(<App />);

    expect(
      screen.getByRole("heading", { name: /Outputs & Draft Review/i }),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/Waking up free-tier backend/i),
    ).not.toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(650);
    });

    expect(
      screen.getByText(
        /Waking up free-tier backend \(~45 s on cold start\)… Or try Replay mode once ready\./i,
      ),
    ).toBeInTheDocument();

    await act(async () => {
      resolveHealthz(
        new Response(
          JSON.stringify({ status: "ok", app_env: "test", git_sha: "dev" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(
      screen.queryByText(/Waking up free-tier backend/i),
    ).not.toBeInTheDocument();
  });
});
