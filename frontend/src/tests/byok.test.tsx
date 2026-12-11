import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";
import { ByokModal } from "../components/ByokModal";
import { ApiError, createRun, normalizeErrorPayload } from "../lib/api";
import { ByokProvider, useByok } from "../lib/byok";
import { SignalDecisionInSchema } from "../lib/schemas";

function TriggerCreateRunHarness() {
  const { getHeaders, hasByok, provider } = useByok();

  return (
    <div>
      <span data-testid="byok-status">
        {hasByok ? `active:${provider}` : "inactive"}
      </span>
      <button
        type="button"
        onClick={() => {
          void createRun(
            { mode: "demo", scenario_id: "s1_pricing_overhaul" },
            getHeaders(),
          );
        }}
      >
        Trigger createRun
      </button>
    </div>
  );
}

describe("BYOK memory-only storage and header injection", () => {
  let setItemSpy: ReturnType<typeof vi.spyOn>;
  let cookieSetSpy: Mock<(value: string) => void>;
  let originalCookieDesc: PropertyDescriptor | undefined;
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();

    setItemSpy = vi.spyOn(Storage.prototype, "setItem");

    originalCookieDesc = Object.getOwnPropertyDescriptor(
      Document.prototype,
      "cookie",
    );
    cookieSetSpy = vi.fn();
    Object.defineProperty(document, "cookie", {
      configurable: true,
      get: () => "",
      set: (value: string) => {
        cookieSetSpy(value);
      },
    });

    fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(JSON.stringify({ run_id: "run_01", state: "CREATED" }), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    if (originalCookieDesc) {
      Object.defineProperty(document, "cookie", originalCookieDesc);
    } else {
      delete (document as unknown as { cookie?: string }).cookie;
    }
  });

  it("never writes to localStorage, sessionStorage, or document.cookie and attaches/omits BYOK headers cleanly", async () => {
    const view = render(
      <ByokProvider>
        <ByokModal />
        <TriggerCreateRunHarness />
      </ByokProvider>,
    );

    // 1. Before saving a key, createRun must omit BYOK headers.
    fireEvent.click(screen.getByRole("button", { name: /Trigger createRun/i }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const firstHeaders = fetchMock.mock.calls[0][1]?.headers as Record<
      string,
      string
    >;
    expect(firstHeaders["X-RivalDiff-BYOK-Provider"]).toBeUndefined();
    expect(firstHeaders["X-RivalDiff-BYOK-Key"]).toBeUndefined();

    // 2. Open modal, verify password input, autocomplete="off", memory-only notice, and links.
    fireEvent.click(
      screen.getByRole("button", { name: /Add free API key \(BYOK\)/i }),
    );

    const keyInput = screen.getByLabelText(/^API key$/i) as HTMLInputElement;
    expect(keyInput).toHaveAttribute("type", "password");
    expect(keyInput).toHaveAttribute("autocomplete", "off");

    expect(
      screen.getByText(
        /Your key stays in this browser tab's memory and is sent only with your own requests over HTTPS\. It is never stored or logged\. Closing the tab forgets it\./i,
      ),
    ).toBeInTheDocument();

    const groqLink = screen.getByRole("link", { name: /console\.groq\.com/i });
    const geminiLink = screen.getByRole("link", {
      name: /aistudio\.google\.com/i,
    });
    const openrouterLink = screen.getByRole("link", {
      name: /openrouter\.ai/i,
    });
    for (const link of [groqLink, geminiLink, openrouterLink]) {
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    }

    // 3. Select Gemini, enter a key, and Save.
    fireEvent.change(screen.getByLabelText(/^Provider$/i), {
      target: { value: "gemini" },
    });
    fireEvent.change(keyInput, {
      target: { value: "AIza-test-memory-key-123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save key/i }));

    await waitFor(() => {
      expect(screen.getByTestId("byok-status")).toHaveTextContent(
        "active:gemini",
      );
    });
    expect(screen.getByText(/BYOK: Gemini ✓/i)).toBeInTheDocument();

    // 4. Trigger createRun and assert BYOK headers are injected.
    fireEvent.click(screen.getByRole("button", { name: /Trigger createRun/i }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    const secondHeaders = fetchMock.mock.calls[1][1]?.headers as Record<
      string,
      string
    >;
    expect(secondHeaders["X-RivalDiff-BYOK-Provider"]).toBe("gemini");
    expect(secondHeaders["X-RivalDiff-BYOK-Key"]).toBe(
      "AIza-test-memory-key-123",
    );

    // 5. Re-open modal and Clear key.
    fireEvent.click(
      screen.getByRole("button", { name: /Add free API key \(BYOK\)/i }),
    );
    fireEvent.click(screen.getByRole("button", { name: /Clear key/i }));

    await waitFor(() => {
      expect(screen.getByTestId("byok-status")).toHaveTextContent("inactive");
    });

    // 6. Trigger createRun after Clear and assert BYOK headers are omitted again.
    fireEvent.click(screen.getByRole("button", { name: /Trigger createRun/i }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
    const thirdHeaders = fetchMock.mock.calls[2][1]?.headers as Record<
      string,
      string
    >;
    expect(thirdHeaders["X-RivalDiff-BYOK-Provider"]).toBeUndefined();
    expect(thirdHeaders["X-RivalDiff-BYOK-Key"]).toBeUndefined();

    // 7. Unmount and remount verifies fresh in-memory state starts empty.
    view.unmount();
    render(
      <ByokProvider>
        <ByokModal />
        <TriggerCreateRunHarness />
      </ByokProvider>,
    );
    expect(screen.getByTestId("byok-status")).toHaveTextContent("inactive");

    // 8. Assert zero writes to localStorage, sessionStorage, and document.cookie.
    expect(setItemSpy).not.toHaveBeenCalled();
    expect(cookieSetSpy).not.toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it("blocks saving an empty/whitespace-only key", () => {
    render(
      <ByokProvider>
        <ByokModal />
      </ByokProvider>,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Add free API key \(BYOK\)/i }),
    );
    fireEvent.change(screen.getByLabelText(/^API key$/i), {
      target: { value: "   " },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save key/i }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      /Paste a non-empty API key/i,
    );
    expect(setItemSpy).not.toHaveBeenCalled();
    expect(cookieSetSpy).not.toHaveBeenCalled();
  });
});

describe("API error normalization and schema guards", () => {
  it("normalizes all 3 backend error shapes into ApiError", () => {
    const illegal = normalizeErrorPayload(
      409,
      JSON.stringify({
        error: "illegal_transition",
        state: "AWAITING_HUMAN_REVIEW",
        allowed: ["decision_saved", "submit_decisions"],
      }),
    );
    expect(illegal).toBeInstanceOf(ApiError);
    expect(illegal.status).toBe(409);
    expect(illegal.code).toBe("illegal_transition");
    expect(illegal.state).toBe("AWAITING_HUMAN_REVIEW");
    expect(illegal.allowed).toEqual(["decision_saved", "submit_decisions"]);

    const httpWrappedObj = normalizeErrorPayload(
      409,
      JSON.stringify({
        detail: {
          error: "illegal_transition",
          state: "CREATED",
          allowed: ["start_ingest"],
          action: "submit_decisions",
        },
      }),
    );
    expect(httpWrappedObj.code).toBe("illegal_transition");
    expect(httpWrappedObj.action).toBe("submit_decisions");

    const pydantic422 = normalizeErrorPayload(
      422,
      JSON.stringify({
        detail: [
          {
            loc: ["body", "rationale"],
            msg: "String should have at least 20 characters",
            type: "string_too_short",
          },
        ],
      }),
    );
    expect(pydantic422.status).toBe(422);
    expect(pydantic422.message).toContain("rationale");

    const rateLimitText = normalizeErrorPayload(
      429,
      "Rate limit exceeded: 6 per 1 hour",
    );
    expect(rateLimitText.status).toBe(429);
    expect(rateLimitText.message).toContain("Rate limit exceeded");
  });

  it("validates SignalDecisionInSchema rationale and stance rules", () => {
    const generic = SignalDecisionInSchema.safeParse({
      verdict: "ignore_noise",
      stance: null,
      rationale: "looks good",
      time_on_signal_ms: 1000,
    });
    expect(generic.success).toBe(false);

    const missingStance = SignalDecisionInSchema.safeParse({
      verdict: "material_threat",
      stance: null,
      rationale: "Agencies hate per-seat creep and flat pricing protects us.",
      time_on_signal_ms: 1200,
    });
    expect(missingStance.success).toBe(false);

    const valid = SignalDecisionInSchema.safeParse({
      verdict: "material_threat",
      stance: "counter_position",
      rationale: "Agencies hate per-seat creep and flat pricing protects us.",
      time_on_signal_ms: 1200,
    });
    expect(valid.success).toBe(true);
  });
});
