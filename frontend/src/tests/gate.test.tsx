import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ByokModal } from "../components/ByokModal";
import { DiffView } from "../components/DiffView";
import { ByokProvider } from "../lib/byok";
import type { Decision, RunDetail, Signal } from "../lib/schemas";
import Gate from "../pages/Gate";

function makeSignal(overrides: Partial<Signal> = {}): Signal {
  return {
    signal_id: "sig_01",
    llm: {
      chunk_ids: ["c01"],
      quote_chunk_id: "c01",
      change_type: "pricing_shift",
      severity_estimate: "high",
      headline: "Team plan raised from €8 to €10 per user",
      before_quote: "Team — €8 per user / month",
      after_quote: "Team — €10 per user / month",
      source_url: "https://checkwise.example/pricing",
      section_label: "Pricing > Team",
      reasoning:
        "Checkwise increased its Team per-seat price by 25 percent while keeping per-user billing.",
      confidence_score: 0.82,
      counter_interpretation: {
        why_you_might_ignore_this:
          "They raised the annual discount at the same time, so annual revenue per seat may be flat.",
        alternative_explanation: "ab_test",
        evidence_that_would_confirm:
          "Check the annual billing toggle again in 7 days.",
      },
    },
    source_url: "https://checkwise.example/pricing",
    section_label: "Pricing > Team",
    before_verification: "verified_exact",
    after_verification: "verified_exact",
    grounded: true,
    evidence_strength: 0.92,
    evidence_label: "strong",
    overconfident: false,
    provider: "groq_gpt_oss_120b",
    model: "openai/gpt-oss-120b",
    replayed: false,
    founder_created: false,
    chunk_ids: ["c01"],
    ...overrides,
  };
}

function makeRunDetail(overrides: Partial<RunDetail> = {}): RunDetail {
  return {
    run_id: "run_gate_01",
    mode: "demo",
    scenario_id: "s1_pricing_overhaul",
    state: "AWAITING_HUMAN_REVIEW",
    chaos_enabled: false,
    error_message: null,
    created_at: "2026-12-08T10:00:00Z",
    updated_at: "2026-12-08T10:01:00Z",
    expires_at: "2026-12-15T10:00:00Z",
    inputs: {
      positioning: {
        product_name: "Tallyflow",
        positioning: "Async Slack check-ins into client reports.",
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
      chunks: [
        {
          chunk_id: "c01",
          url: "https://checkwise.example/pricing",
          section_label: "Pricing > Team",
          kind: "price",
          op: "modified",
          before_text: "Team — €8 per user / month",
          after_text: "Team — €10 per user / month",
          score: 0.88,
          numeric_delta: true,
          keyword_delta: true,
          keywords_added: ["€10"],
          keywords_removed: ["€8"],
          material: true,
        },
        {
          chunk_id: "c02",
          url: "https://checkwise.example/pricing",
          section_label: "Pricing > Scale",
          kind: "cta",
          op: "replaced",
          before_text: "Start 14-day trial",
          after_text: "Talk to sales",
          score: 0.72,
          numeric_delta: false,
          keyword_delta: true,
          keywords_added: ["sales"],
          keywords_removed: ["trial"],
          material: true,
        },
      ],
      material_chunk_ids: ["c01", "c02"],
      uncovered_chunk_ids: [],
      overflow_chunk_ids: [],
      unclassified_chunk_ids: [],
    },
    signals: [makeSignal()],
    decisions: [],
    drafts: [],
    founder_to_confirm: [],
    llm_calls: [],
    frugality: {
      naive_tokens_clean: 4000,
      naive_tokens_raw_html: 12000,
      diff_prompt_tokens_est: 600,
      saved_pct_clean: 0.85,
      saved_pct_raw: 0.95,
    },
    telemetry: {
      successful_calls: 1,
      total_attempts: 1,
      prompt_tokens: 600,
      completion_tokens: 250,
      reasoning_tokens: 0,
      cost_eur: 0,
    },
    cognitive_metrics: {
      signals_total: 1,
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

function renderGate(runId = "run_gate_01") {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <ByokProvider>
        <MemoryRouter initialEntries={[`/run/${runId}/gate`]}>
          <Routes>
            <Route path="/run/:id/gate" element={<Gate />} />
            <Route
              path="/run/:id/outputs"
              element={<h1>Outputs &amp; Draft Review</h1>}
            />
            <Route path="/" element={<h1>Setup Home</h1>} />
          </Routes>
        </MemoryRouter>
      </ByokProvider>
    </QueryClientProvider>,
  );
}

describe("Milestone M3: Strategic Stance Gate", () => {
  let runState: RunDetail;
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    runState = makeRunDetail();

    fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith(`/api/runs/${runState.run_id}`) && method === "GET") {
        return new Response(JSON.stringify(runState), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      const gutMatch = url.match(/\/api\/runs\/[^/]+\/signals\/([^/]+)\/gut$/);
      if (gutMatch && method === "PUT") {
        const signalId = decodeURIComponent(gutMatch[1]);
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          gut_verdict?: Decision["gut_verdict"];
          gut_skipped?: boolean;
        };
        const gutRes = {
          run_id: runState.run_id,
          signal_id: signalId,
          gut_verdict: body.gut_skipped ? null : (body.gut_verdict ?? null),
          gut_skipped: Boolean(body.gut_skipped),
          gut_at: "2026-12-08T10:02:00Z",
        };
        const existingIdx = runState.decisions.findIndex(
          (d) => d.signal_id === signalId,
        );
        const merged: Decision =
          existingIdx >= 0
            ? {
                ...runState.decisions[existingIdx],
                gut_verdict: gutRes.gut_verdict,
                gut_skipped: gutRes.gut_skipped,
                gut_at: gutRes.gut_at,
              }
            : {
                run_id: runState.run_id,
                signal_id: signalId,
                gut_verdict: gutRes.gut_verdict,
                gut_skipped: gutRes.gut_skipped,
                gut_at: gutRes.gut_at,
                verdict: null,
                stance: null,
                rationale: null,
                override_change_type: null,
                override_severity: null,
                manually_verified_quote: false,
                time_on_signal_ms: 0,
                decided_at: null,
              };
        if (existingIdx >= 0) {
          runState.decisions[existingIdx] = merged;
        } else {
          runState.decisions.push(merged);
        }
        return new Response(JSON.stringify(gutRes), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      const decMatch = url.match(
        /\/api\/runs\/[^/]+\/signals\/([^/]+)\/decision$/,
      );
      if (decMatch && method === "PUT") {
        const signalId = decodeURIComponent(decMatch[1]);
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          verdict: Decision["verdict"];
          stance: Decision["stance"];
          rationale: string;
          override_change_type?: Decision["override_change_type"];
          override_severity?: Decision["override_severity"];
          manually_verified_quote?: boolean;
          time_on_signal_ms: number;
        };
        const existing = runState.decisions.find(
          (d) => d.signal_id === signalId,
        );
        const saved: Decision = {
          run_id: runState.run_id,
          signal_id: signalId,
          gut_verdict: existing?.gut_verdict ?? null,
          gut_skipped: existing?.gut_skipped ?? false,
          gut_at: existing?.gut_at ?? null,
          verdict: body.verdict,
          stance: body.stance,
          rationale: body.rationale,
          override_change_type: body.override_change_type ?? null,
          override_severity: body.override_severity ?? null,
          manually_verified_quote: Boolean(body.manually_verified_quote),
          time_on_signal_ms: body.time_on_signal_ms,
          decided_at: "2026-12-08T10:03:00Z",
        };
        const idx = runState.decisions.findIndex(
          (d) => d.signal_id === signalId,
        );
        if (idx >= 0) {
          runState.decisions[idx] = saved;
        } else {
          runState.decisions.push(saved);
        }
        return new Response(JSON.stringify(saved), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      if (url.endsWith("/decisions/submit") && method === "POST") {
        runState.state = "DECISIONS_SUBMITTED";
        return new Response(
          JSON.stringify({
            run_id: runState.run_id,
            state: "DECISIONS_SUBMITTED",
            decided: runState.signals.length,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      if (url.endsWith("/synthesize") && method === "POST") {
        runState.state = "AWAITING_DRAFT_REVIEW";
        return new Response(
          JSON.stringify({
            run_id: runState.run_id,
            state: "AWAITING_DRAFT_REVIEW",
            drafts_count: 2,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      return new Response(JSON.stringify({ detail: "Not found" }), {
        status: 404,
      });
    });

    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("enforces blind-first reveal on Step A and places CounterInterpretation before AI claim in DOM", async () => {
    renderGate();

    await screen.findByText(/STEP A · Evidence first/i);
    expect(screen.getByText(/Team — €8 per user \/ month/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Team — €10 per user \/ month/i),
    ).toBeInTheDocument();

    // Step B & Step C must NOT be in the DOM before gut verdict or skip.
    expect(
      screen.queryByText(/Why you might ignore this/i),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Checkwise increased its Team per-seat price/i),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/STEP C · Your call/i)).not.toBeInTheDocument();

    // Record blind gut verdict with keyboard shortcut "1" (Threat).
    fireEvent.keyDown(window, { key: "1" });

    await screen.findByText(/STEP B · AI read/i);
    expect(
      screen.getByText(/Checkwise increased its Team per-seat price/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /Confirm by:\s*Check the annual billing toggle again in 7 days\./i,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/A\/B test/i)).toBeInTheDocument();
    expect(screen.getByText(/STEP C · Your call/i)).toBeInTheDocument();

    // Mobile <768px order invariant: CounterInterpretation MUST precede AI claim in DOM order.
    const counterEl = screen.getByLabelText(/Why you might ignore this/i);
    const aiClaimEl = screen.getByLabelText(/What the AI thinks/i);
    const pos = counterEl.compareDocumentPosition(aiClaimEl);
    expect(pos & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    // Verify PUT /gut was called with gut_verdict: "threat".
    const gutCall = fetchMock.mock.calls.find(([u, i]) =>
      String(u).endsWith("/gut") && i?.method === "PUT",
    );
    expect(gutCall).toBeDefined();
    expect(JSON.parse(String(gutCall?.[1]?.body))).toEqual({
      gut_verdict: "threat",
      gut_skipped: false,
    });
  });

  it("blocks short, <5 word, generic, >280 char, and anti-copy rationales with inline errors", async () => {
    runState.decisions = [
      {
        signal_id: "sig_01",
        gut_verdict: "threat",
        gut_skipped: false,
        gut_at: "2026-12-08T10:01:30Z",
        verdict: null,
        stance: null,
        rationale: null,
        override_change_type: null,
        override_severity: null,
        manually_verified_quote: false,
        time_on_signal_ms: 0,
        decided_at: null,
      },
    ];

    renderGate();
    await screen.findByText(/STEP C · Your call/i);

    // Privacy notice always visible in Step C.
    expect(
      screen.getByText(
        /Sent to a free-tier LLM\. Don't include confidential data\./i,
      ),
    ).toBeInTheDocument();

    // Select Ignore / noise so stance isn't required while testing rationale checks.
    fireEvent.click(screen.getByRole("radio", { name: /Ignore \/ noise/i }));

    const textarea = screen.getByLabelText(
      /Why does this fit your strategy and buyers/i,
    );
    const saveBtn = screen.getByRole("button", {
      name: /Save & next signal/i,
    });

    // 1. Too short (<20 chars) & <5 words.
    fireEvent.change(textarea, { target: { value: "Too short text" } });
    expect(
      screen.getByText(
        /Explain your reasoning in one real sentence \(5\+ words, 20–280 characters\)\./i,
      ),
    ).toBeInTheDocument();
    fireEvent.click(saveBtn);

    // 2. >=20 chars but <5 words.
    fireEvent.change(textarea, {
      target: { value: "Supercalifragilisticexpialidocious" },
    });
    expect(
      screen.getByText(
        /Explain your reasoning in one real sentence \(5\+ words, 20–280 characters\)\./i,
      ),
    ).toBeInTheDocument();
    fireEvent.click(saveBtn);

    // 3. Generic rationale ("looks good").
    fireEvent.change(textarea, { target: { value: "looks good" } });
    expect(
      screen.getByText(
        /Explain your reasoning in one real sentence \(5\+ words, 20–280 characters\)\./i,
      ),
    ).toBeInTheDocument();
    fireEvent.click(saveBtn);

    // 4. Too long (>280 chars).
    fireEvent.change(textarea, {
      target: { value: "Agencies prefer flat pricing. ".repeat(12) },
    });
    expect(
      screen.getByText(/Keep rationale within 280 characters\./i),
    ).toBeInTheDocument();
    fireEvent.click(saveBtn);

    // 5. Anti-copy check (>=85% similarity to AI reasoning).
    fireEvent.change(textarea, {
      target: {
        value:
          "Checkwise increased its Team per-seat price by 25 percent while keeping per-user billing.",
      },
    });
    expect(
      screen.getByText(
        /Use your own words: why does this fit your buyers\?/i,
      ),
    ).toBeInTheDocument();
    fireEvent.click(saveBtn);

    // None of the invalid attempts should have sent PUT /decision.
    const decisionCalls = fetchMock.mock.calls.filter(([u, i]) =>
      String(u).endsWith("/decision") && i?.method === "PUT",
    );
    expect(decisionCalls).toHaveLength(0);
  });

  it("disables Material threat for unverified quotes until founder checks verification box", async () => {
    runState.signals = [
      makeSignal({
        grounded: false,
        before_verification: "unverified",
        after_verification: "unverified",
        evidence_label: "weak",
        evidence_strength: 0.2,
      }),
    ];
    runState.decisions = [
      {
        signal_id: "sig_01",
        gut_verdict: null,
        gut_skipped: true,
        gut_at: "2026-12-08T10:01:30Z",
        verdict: null,
        stance: null,
        rationale: null,
        override_change_type: null,
        override_severity: null,
        manually_verified_quote: false,
        time_on_signal_ms: 0,
        decided_at: null,
      },
    ];

    renderGate();
    await screen.findByText(/STEP C · Your call/i);

    const materialRadio = screen.getByRole("radio", {
      name: /Material threat/i,
    });
    expect(materialRadio).toBeDisabled();

    const verifyCheckbox = screen.getByRole("checkbox", {
      name: /I checked the diff myself and this change is real\./i,
    });
    fireEvent.click(verifyCheckbox);

    expect(materialRadio).not.toBeDisabled();
    fireEvent.click(materialRadio);

    // Selecting Material threat reveals StanceSelector with trade-offs.
    expect(screen.getByText(/Strategic stance \(required\)/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: /Counter-Position/i }));
    expect(
      screen.getByText(/Turns their move into your differentiation/i),
    ).toBeInTheDocument();
  });

  it("has no bulk Approve All button, saves via Ctrl+Enter, and shows Submit modal summary", async () => {
    runState.signals = [
      makeSignal({ signal_id: "sig_01" }),
      makeSignal({
        signal_id: "sig_02",
        chunk_ids: ["c02"],
        llm: {
          chunk_ids: ["c02"],
          quote_chunk_id: "c02",
          change_type: "packaging_change",
          severity_estimate: "low",
          headline: "Scale CTA switched to Talk to sales",
          before_quote: "Start 14-day trial",
          after_quote: "Talk to sales",
          source_url: "https://checkwise.example/pricing",
          section_label: "Pricing > Scale",
          reasoning: "Checkwise added sales qualification to its top tier.",
          confidence_score: 0.65,
          counter_interpretation: {
            why_you_might_ignore_this:
              "Enterprise-only CTA does not affect 10–50 person agencies.",
            alternative_explanation: "different_icp",
            evidence_that_would_confirm: "Review trial signups next week.",
          },
        },
      }),
    ];
    // sig_01 already decided (gut: threat -> final: material_threat).
    // sig_02 has gut: threat, pending final decision (we'll mark ignore_noise -> 1 gut-vs-final shift).
    runState.decisions = [
      {
        signal_id: "sig_01",
        gut_verdict: "threat",
        gut_skipped: false,
        gut_at: "2026-12-08T10:01:00Z",
        verdict: "material_threat",
        stance: "counter_position",
        rationale:
          "Agencies hate per-seat creep; our flat €49 pricing wins budget predictable deals.",
        override_change_type: null,
        override_severity: null,
        manually_verified_quote: false,
        time_on_signal_ms: 4200,
        decided_at: "2026-12-08T10:01:30Z",
      },
      {
        signal_id: "sig_02",
        gut_verdict: "threat",
        gut_skipped: false,
        gut_at: "2026-12-08T10:02:00Z",
        verdict: null,
        stance: null,
        rationale: null,
        override_change_type: null,
        override_severity: null,
        manually_verified_quote: false,
        time_on_signal_ms: 0,
        decided_at: null,
      },
    ];

    renderGate();
    await screen.findByText(/STEP C · Your call/i);

    // No bulk Approve All button anywhere.
    expect(
      screen.queryByRole("button", { name: /approve all/i }),
    ).not.toBeInTheDocument();

    const submitBtn = screen.getByRole("button", {
      name: /Submit all decisions/i,
    });
    expect(submitBtn).toBeDisabled();

    // Decide sig_02 as Ignore / noise (differs from gut "threat") and save via Ctrl+Enter.
    fireEvent.click(screen.getByRole("radio", { name: /Ignore \/ noise/i }));
    const textarea = screen.getByLabelText(
      /Why does this fit your strategy and buyers/i,
    );
    fireEvent.change(textarea, {
      target: {
        value:
          "Enterprise sales gating targets large orgs, not our 10 to 50 person agency buyers.",
      },
    });
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });

    await waitFor(() => {
      expect(submitBtn).not.toBeDisabled();
    });

    fireEvent.click(submitBtn);

    // Submit modal displays verdict counts and gut-vs-final count.
    await screen.findByText(
      /You marked 1 Material Threat, 1 Noise, 0 Needs More Evidence\./i,
    );
    expect(
      screen.getByText(
        /Your final verdict differed from your gut on 1 signal\./i,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Only the 1 threat will be used to draft outputs\./i),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: /Confirm & generate/i }),
    );

    await screen.findByRole("heading", { name: /Outputs & Draft Review/i });
    expect(
      fetchMock.mock.calls.some(([u]) => String(u).endsWith("/decisions/submit")),
    ).toBe(true);
    expect(
      fetchMock.mock.calls.some(([u]) => String(u).endsWith("/synthesize")),
    ).toBe(true);
  });

  it("renders DiffView safely without dangerouslySetInnerHTML or unsafe javascript: links", () => {
    render(
      <DiffView
        chunks={[
          {
            chunk_id: "c_xss",
            url: "javascript:alert(1)",
            section_label: "Pricing",
            kind: "price",
            op: "modified",
            before_text: "<script>alert('before')</script>",
            after_text: "<img src=x onerror=alert(2)>",
            score: 0.9,
            numeric_delta: false,
            keyword_delta: false,
            keywords_added: [],
            keywords_removed: [],
            material: true,
          },
        ]}
      />,
    );

    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(
      screen.getByText("<script>alert('before')</script>"),
    ).toBeInTheDocument();
    expect(screen.getByText("<img src=x onerror=alert(2)>")).toBeInTheDocument();
  });

  it("ignores 1/2/3 gut shortcuts while another dialog (e.g. ByokModal) is open", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <ByokProvider>
          <MemoryRouter initialEntries={[`/run/${runState.run_id}/gate`]}>
            <ByokModal />
            <Routes>
              <Route path="/run/:id/gate" element={<Gate />} />
            </Routes>
          </MemoryRouter>
        </ByokProvider>
      </QueryClientProvider>,
    );

    await screen.findByText(/STEP A · Evidence first/i);

    fireEvent.click(
      screen.getByRole("button", { name: /Add free API key \(BYOK\)/i }),
    );
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toBeInTheDocument();

    const closeBtn = screen.getByRole("button", { name: /Close BYOK modal/i });
    closeBtn.focus();

    fireEvent.keyDown(closeBtn, { key: "1" });
    fireEvent.keyDown(window, { key: "2" });
    fireEvent.keyDown(window, { key: "3" });

    const gutCallsWhileOpen = fetchMock.mock.calls.filter(
      ([u, i]) => String(u).endsWith("/gut") && i?.method === "PUT",
    );
    expect(gutCallsWhileOpen).toHaveLength(0);
    expect(
      screen.queryByText(/Why you might ignore this/i),
    ).not.toBeInTheDocument();

    fireEvent.click(closeBtn);
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });

    fireEvent.keyDown(window, { key: "1" });
    await screen.findByText(/STEP B · AI read/i);
    const gutCallsAfterClose = fetchMock.mock.calls.filter(
      ([u, i]) => String(u).endsWith("/gut") && i?.method === "PUT",
    );
    expect(gutCallsAfterClose).toHaveLength(1);
  });
});
