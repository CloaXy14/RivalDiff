import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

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

  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/healthz")) {
        return new Response(
          JSON.stringify({ status: "ok", app_env: "test", git_sha: "dev" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/demo/scenarios")) {
        return new Response(JSON.stringify({ scenarios: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ detail: "Run not found" }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("RivalDiff Phase 4 shell routes", () => {
  it("renders Setup at / with header widgets", () => {
    window.history.pushState({}, "", "/");
    render(<App />);
    expect(
      screen.getByRole("heading", { name: /Know what changed\. Decide what it means\./i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Add free API key \(BYOK\)/i }),
    ).toBeInTheDocument();
    expect(screen.getByText(/0 calls · 0 tokens · €0\.00/i)).toBeInTheDocument();
  });

  it("renders Pipeline Progress at /run/:id", () => {
    window.history.pushState({}, "", "/run/run_123");
    render(<App />);
    expect(screen.getByRole("heading", { name: /Pipeline Progress/i })).toBeInTheDocument();
    expect(screen.getByText(/run run_123/i)).toBeInTheDocument();
  });

  it("renders No Material Change at /run/:id/no-change", () => {
    window.history.pushState({}, "", "/run/run_123/no-change");
    render(<App />);
    expect(
      screen.getByRole("heading", { name: /No Material Change Detected/i }),
    ).toBeInTheDocument();
  });

  it("renders Strategic Stance Gate at /run/:id/gate", () => {
    window.history.pushState({}, "", "/run/run_123/gate");
    render(<App />);
    expect(screen.getByRole("heading", { name: /Strategic Stance Gate/i })).toBeInTheDocument();
  });

  it("renders Outputs & Draft Review at /run/:id/outputs", () => {
    window.history.pushState({}, "", "/run/run_123/outputs");
    render(<App />);
    expect(
      screen.getByRole("heading", { name: /Outputs & Draft Review/i }),
    ).toBeInTheDocument();
  });

  it("renders Decision Audit Log at /run/:id/audit", () => {
    window.history.pushState({}, "", "/run/run_123/audit");
    render(<App />);
    expect(screen.getByRole("heading", { name: /Decision Audit Log/i })).toBeInTheDocument();
  });
});
