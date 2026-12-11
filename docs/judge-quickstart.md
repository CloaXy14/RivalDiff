# RivalDiff — Judge Quickstart (60 Seconds, €0.00)

RivalDiff is a deterministic-first competitor positioning and pricing watchdog built for the **AI Agents for Founders Challenge — HETIC 2026**. Every testing path below runs at **€0.00** with zero credit cards, zero paid APIs, and zero sign-up required.

---

## Test RivalDiff in 60 Seconds

1. **Open RivalDiff** via the hosted Vercel URL (or locally at `http://localhost:5173` after running `docker compose up --build` or `make dev`).
   - On a cold free-tier Render instance, the top cold-start banner reads *"Waking up free-tier backend (~45 s on cold start)… Or try Replay mode once ready."* Wait for readiness or tick **Run in Cached Replay mode** on Setup to skip live provider latency.
2. **Launch Scenario S1:** On the Setup screen (`/`), click **`▶ S1` (`Pricing tier overhaul`)** to compare fictional product **Tallyflow** (€49/month flat pricing) against **Checkwise** (`https://checkwise.example/pricing`).
   - Watch Stage 1 (HTML extraction) and Stage 2 (noise masking + structural diff) complete at **0 LLM tokens**, suppressing footer years, cookie banners, and timestamps before only material diff chunks reach the free-tier LLM router.
   - Check the persistent **Frugality Meter** in the top bar for live call count, token counts, `% saved` vs clean/raw baselines, active provider, and **`€0.00`**.
3. **Complete the Strategic Stance Gate (`/run/<id>/gate`):**
   - **Step A (Blind Gut Verdict):** Record your independent read first (`1`, `2`, or `3` keyboard shortcuts work) before seeing the AI interpretation.
   - **Step B (Reveal & Counter-Evidence):** Inspect the AI classification and verbatim `before`/`after` quotes (verified deterministically against the diff) side-by-side with the amber **"Why you might ignore this"** counter-interpretation.
   - **Verify the Server-Enforced HTTP `409` Gate:** Trying to call `POST /api/runs/<id>/synthesize` prematurely while in `AWAITING_HUMAN_REVIEW` returns **HTTP `409 Conflict`** (`{"error": "illegal_transition", "state": "AWAITING_HUMAN_REVIEW", ...}`). Synthesis is blocked on the server until every signal is decided.
   - **Step C (Your Call):** Choose a final verdict (`Material threat`, `Ignore / noise`, or `Needs more evidence`), select a strategic stance (`Ignore`, `Match`, `Counter-Position`, or `Double Down on Differentiator`) for material threats, enter an original one-sentence founder rationale (20–280 chars, ≥5 words), and click **Save & next signal →**. When all signals are decided, click **Submit all decisions** → **Confirm & generate**.
4. **Review Drafts & Export Audit Chain (`/run/<id>/outputs` & `/run/<id>/audit`):**
   - Inspect the stance-conditioned battlecard and landing-page copy drafts (each retains a `DRAFT` watermark until you individually **Accept**, **Edit**, or **Reject** it — there is no bulk `"Approve All"` shortcut).
   - Open **Audit Log** to verify the **`Chain intact`** SHA-256 hash-chain badge and download `audit.json`, `audit.md`, or `battlecard.md`. You can independently verify any exported `audit.json` locally:
     ```bash
     python3 scripts/verify_audit.py path/to/rivaldiff-<run_id>-audit.json
     ```
5. **Verify the 0-Token Short-Circuit (`▶ S3`):**
   - Return to Setup and click **`▶ S3` (`Noisy non-material change`)**. All 11 cosmetic edits (copyright year, cookie banner, UTC clock, relative time, curly quotes, whitespace, UTM query parameters, nav order, CSRF token, hashed bundle filename, en-dash) are filtered deterministically.
   - RivalDiff short-circuits with **`No Material Change Detected`** and **0 LLM tokens spent** (`0 calls · 0 tokens · 100% saved · €0.00`).
6. **Optional — Test Live 429 Fallback (`Simulate Groq rate limit (429)`):**
   - On Setup (with Replay mode unchecked and free server/BYOK keys configured), tick **Simulate Groq rate limit (429)** before clicking **`▶ S1`**. The Frugality Meter logs the injected `429` on Groq and the automatic fallback to Google Gemini (`gemini-3.1-flash-lite`), while keeping runtime cost at **€0.00**.

---

## Four Zero-Cost Ways to Test (€0.00)

| Path | Steps for a judge | Keys required | What runs |
|---|---|---|---|
| **A. Live Demo (Hosted / Default)** | Open the hosted Vercel URL (or `http://localhost:5173` with server keys in `.env`) → click **`▶ S1`**, **`▶ S2`**, or **`▶ S3`** | None | Real free-tier LLM calls (`groq/openai/gpt-oss-120b` → `gemini-3.1-flash-lite` → `gemini-3.5-flash-lite` → `groq/qwen/qwen3-32b`). Automatically degrades to Cached Replay or deterministic template synthesis if shared free quotas are exhausted. |
| **B. Bring Your Own Free Key (BYOK)** | Click **Add free API key** in the top bar → select **Groq**, **Google Gemini**, or **OpenRouter (`:free`)** → paste your free key → run `S1`/`S2` or custom URLs | Your own free-tier key (no credit card required on Groq or Google AI Studio) | Stored in React tab memory only (zero `localStorage`, `sessionStorage`, or cookies). Sent per request via `X-RivalDiff-BYOK-Provider` and `X-RivalDiff-BYOK-Key` headers and stripped before ASGI logging. |
| **C. Cached Demo Replay** | Tick **Run in Cached Replay mode** on Setup (or triggered automatically when shared quotas are exhausted) → click **`▶ S1`** or **`▶ S2`** | None | Loads recorded real Call #1 output (`demo/scenarios/*/replay_call1.json`) and re-runs full Pydantic validation and deterministic verbatim citation verification. The Strategic Stance Gate stays 100% live; Call #2 uses a live free provider if available or the `0`-token Jinja2 template synthesizer. |
| **D. Local Container Stack / Ollama** | `git clone <repo-url> && cd RivalDiff && cp .env.example .env && docker compose up --build` → open `http://localhost:5173` (or `docker compose --profile ollama up` + `docker compose exec ollama ollama pull qwen3:8b` and set `OLLAMA_BASE_URL=http://ollama:11434`) | Optional (`None` for Replay/Template or Ollama; free keys in `.env` for live cloud calls) | Full containerized stack (`api` on port `8000` + `web` Nginx SPA on port `5173` + optional local `ollama` service on port `11434` for air-gapped open-weight `qwen3:8b` inference). |

---

## Human-Only Setup Prerequisites (Deployment & Live Replay Fixtures)

Two setup actions require external platform credentials or live free-tier API keys and are performed manually by the repository maintainer (never committed as secrets or fabricated in fixtures):

1. **Hosted Deployment Linking (Render + Vercel):**
   - Connect the repository to **Render** using `render.yaml` (`region: frankfurt`, `plan: free`) and set dashboard-only environment variables (`GROQ_API_KEY`, `GEMINI_API_KEY`, optional `OPENROUTER_API_KEY`, `CORS_ALLOWED_ORIGINS`, `GIT_SHA`).
   - Connect the repository to **Vercel Hobby** using `vercel.json` (SPA rewrites and `CSP` / `X-Content-Type-Options` / `Referrer-Policy` security headers) and set `VITE_API_BASE_URL` to the Render service URL.
2. **Recording Frozen Live Replay Fixtures (`replay_call1.json`):**
   - Cached Replay mode and the GitHub Actions Playwright E2E workflow (`.github/workflows/e2e.yml`) expect genuine free-tier Call #1 recordings at `demo/scenarios/s1_pricing_overhaul/replay_call1.json` and `demo/scenarios/s2_enterprise_pivot/replay_call1.json`.
   - Record and commit them using a live free key before triggering live Replay or `e2e.yml` on `main`:
     ```bash
     cd backend && uv run python ../scripts/record_replay.py --scenario s1
     cd backend && uv run python ../scripts/record_replay.py --scenario s2
     ```
   - CI validates committed replay files with `backend/tests/unit/test_replay_prompt_hash.py` so any prompt drift (`classify_v1`) fails immediately until re-recorded.
