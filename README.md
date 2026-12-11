# RivalDiff

**Know what your competitors changed. Decide what it means. €0.00 per run.**

RivalDiff is a deterministic-first competitor positioning and pricing watchdog for early-stage founders and CMOs, built for the **AI Agents for Founders Challenge — HETIC 2026**.

Python strips boilerplate, scrubs incidental contact strings, aligns content blocks, and scores structural diffs at **0 LLM tokens**. Only changed text above the materiality threshold reaches free-tier or open-weight models. Before RivalDiff generates any battlecard or landing-page copy draft, a server-enforced **Strategic Stance Gate** pauses the run so the founder records an independent read first, sees counter-evidence alongside the AI claim, and supplies a strategic stance and one-sentence rationale.

---

## Test RivalDiff in 60 Seconds

See the standalone judge guide in [`docs/judge-quickstart.md`](docs/judge-quickstart.md) (all paths run at `€0.00`).

1. Start the full stack locally with `docker compose up --build` (or `make dev`) and open `http://localhost:5173` (or open your deployed Vercel URL; if a free-tier Render API host is waking from sleep, tick **Run in Cached Replay mode** once ready).
2. Click **`▶ S1` (`Pricing tier overhaul`)** on the setup screen. Watch the deterministic ingest and structural diff finish at `0` tokens, then watch free-tier signal extraction populate verified quotes in the persistent **Frugality Meter**.
3. At the **Strategic Stance Gate**, log your blind gut verdict first (`1`, `2`, or `3` keys work), reveal the AI classification next to the amber *"Why you might ignore this"* counter-interpretation, verify the server gate (premature `POST /api/runs/{id}/synthesize` returns HTTP `409 Conflict`), and submit a final verdict, strategic stance, and one-sentence founder rationale for each signal.
4. Inspect the stance-conditioned battlecard and landing-page copy drafts (every draft keeps a `DRAFT` watermark until you accept, edit, or reject it individually) and export `audit.json`, `audit.md`, or `battlecard.md`.
5. Click **`▶ S3` (`Noisy non-material change`)** to verify the **0-token short-circuit**: `"No Material Change Detected"` with `0` LLM tokens spent. Optional: tick **"Simulate Groq rate limit (429)"** on Setup to trigger an automatic live fallback across free providers in the Frugality Meter.

---

## Four Zero-Cost Ways to Run (€0.00)

| Mode | Setup for a judge | Keys required | What runs |
|---|---|---|---|
| **A. 1-Click Synthetic Demo (`S1`–`S3`)** | Run `docker compose up --build` or `make dev` (or open the hosted URL), open `http://localhost:5173`, click **`▶ S1`**, **`▶ S2`**, or **`▶ S3`** | None for `S3` or template/manual gate; free keys in `.env` (or Render env vars) for live AI calls | Deterministic ingest + diff (`0` tokens), Call #1 free-tier classification when keys exist, live blind-first gate, and stance-conditioned synthesis |
| **B. Bring Your Own Free Key (BYOK)** | Click **Add free API key** in the top bar, pick Groq, Google Gemini, or OpenRouter (`:free`), paste a free key | Your own free-tier key | Sent per request via `X-RivalDiff-BYOK-Provider` and `X-RivalDiff-BYOK-Key` headers; stored in browser tab memory only (`React` context, zero `localStorage`/`sessionStorage`/cookies) and stripped from ASGI request logs |
| **C. Cached Replay & Template Fallback** | Tick **Run in Cached Replay mode** on Setup (or triggered automatically when free quotas are exhausted) | None | Deterministic diff + frozen `replay_call1.json` fixtures re-verified against `classify_v1` + `0`-token Jinja2 template synthesizer ([`template_synth.py`](backend/app/llm/template_synth.py)) so the gate and exports always remain runnable at €0.00 |
| **D. Local Open-Weight Models (Ollama)** | Run `docker compose --profile ollama up`, pull `qwen3:8b`, and set `OLLAMA_BASE_URL=http://ollama:11434` (or `http://localhost:11434` with `make dev`) | None | Fully local open-weight inference (`qwen3:8b`) so founder positioning and competitor diffs stay on your machine |

---

## Local Installation & Quickstart

### Prerequisites

- **Option 1 (Containerized):** Docker & Docker Compose v2
- **Option 2 (Native local dev):** Python `3.12`, [`uv`](https://docs.astral.sh/uv/), Node.js `20+`, `npm`, and Git

### Install and Run Locally

#### Option 1 — Docker Compose (Recommended for Judges)

```bash
cp .env.example .env
docker compose up --build
```

- **Frontend SPA (Nginx proxy):** `http://localhost:5173` (proxies `/api`, `/healthz`, and `/readyz` to `api:8000`)
- **Backend API & OpenAPI Docs:** `http://localhost:8000` and `http://localhost:8000/docs`

For fully local open-weight inference with Ollama (`qwen3:8b`) and zero external API calls:

```bash
docker compose --profile ollama up --build
# In another terminal, pull the open-weight model once:
docker compose exec ollama ollama pull qwen3:8b
# Set OLLAMA_BASE_URL=http://ollama:11434 in .env and restart api
```

#### Option 2 — Native Hot-Reload (`make dev`)

```bash
cp .env.example .env
cd backend && uv sync && cd ..
cd frontend && npm install && cd ..
make dev
```

`make dev` launches both services together:

- **Frontend SPA:** `http://localhost:5173` (Vite proxies `/api`, `/healthz`, and `/readyz` to `http://localhost:8000`)
- **Backend API & OpenAPI Docs:** `http://localhost:8000` and `http://localhost:8000/docs`
- **Health & Readiness:** `GET /healthz` and `GET /readyz`

> **Free-tier hosting configs:** [`render.yaml`](render.yaml) (`region: frankfurt`, `plan: free`) and [`vercel.json`](vercel.json) (SPA rewrites plus `CSP`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer` headers) are included for €0.00 cloud hosting. Linking the GitHub repo to Render and Vercel dashboards and supplying secret env vars are human-only deployment steps.

### Environment Variables

[`.env.example`](.env.example) lists the supported configuration keys with empty values and zero hardcoded secrets:

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Free-tier Groq key for `openai/gpt-oss-120b` (primary) and `qwen/qwen3-32b` (fallback) |
| `GEMINI_API_KEY` | Google AI Studio unpaid key for `gemini-3.1-flash-lite` and `gemini-3.5-flash-lite` |
| `OPENROUTER_API_KEY` | Optional key for `:free` OpenRouter models (`meta-llama/llama-3.3-70b-instruct:free`) |
| `OLLAMA_BASE_URL` | Optional local Ollama base URL (for example `http://localhost:11434`) for open-weight `qwen3:8b` |
| `APP_ENV` | Environment selector (`dev` / `prod` / `test`) |
| `CORS_ALLOWED_ORIGINS` | Comma-separated allowed browser origins |
| `DATABASE_URL` | SQLite database path (ephemeral 7-day TTL purge enabled) |
| `RUN_TTL_DAYS` | Retention window for stored runs before purge (default `7`) |
| `LIVE_RUNS_PER_IP_PER_HOUR` | `slowapi` rate limit on live URL runs per client IP |
| `SHARED_QUOTA_SAFETY_RATIO` | Shared quota headroom guard before tripping Replay fallback |
| `ENABLE_CHAOS` | Enables the demo-only `"Simulate Groq rate limit (429)"` toggle on Setup |
| `GIT_SHA` | Deployed commit SHA exposed in `/readyz` |

RivalDiff enforces its free-only runtime policy at FastAPI startup (`enforce_free_policy()` in [`registry.py`](backend/app/llm/registry.py)): adding `api.openai.com`, `api.anthropic.com`, any provider with `price_per_mtok_eur != 0`, or an OpenRouter model without `:free` stops startup immediately.

---

## How the 5-Stage Pipeline Works

```mermaid
flowchart LR
  Setup["1. Setup / Demo Pick<br/>(SPA)"] -->|"POST /api/runs"| Det["2. Deterministic Ingest & Diff<br/>(0 LLM tokens)"]
  Det -->|"score < 0.45<br/>short-circuit"| NoChg["No Material Change<br/>(0 tokens spent)"]
  Det -->|"diff chunks only"| Router["3. Free-Tier LLM Router<br/>+ Citation Verifier"]
  Router -->|"strict JSON"| Gate["4. Strategic Stance Gate<br/>(HTTP 409 pause)"]
  Gate -->|"verdict + stance + rationale"| Synth["5. Stance-Conditioned Synthesis<br/>or 0-token Template"]
  Synth --> Audit["Draft Review & SHA-256<br/>Hash-Chained Audit Export"]
```

1. **Stage 1 — Snapshot Ingest (`0` tokens):** Loads pre-validated `.example` scenario snapshots ([`demo_loader.py`](backend/app/ingest/demo_loader.py)), fetches live public URLs behind SSRF hop-by-hop + DNS pinning guards ([`url_guard.py`](backend/app/ingest/url_guard.py)), RFC 9309 `robots.txt` checks ([`robots.py`](backend/app/ingest/robots.py)), zero-cookie/bot-wall-aware HTTP fetching ([`fetcher.py`](backend/app/ingest/fetcher.py)), or manual pasted HTML/text (up to `200 KB` per field), then extracts structured headings, paragraphs, list items, pricing rows, and CTAs while pruning mega-menus, footers, scripts, and cookie banners (`E1`–`E5` in [`extractor.py`](backend/app/ingest/extractor.py)) and scrubbing incidental PII ([`pii.py`](backend/app/ingest/pii.py)) before storage or LLM calls.
2. **Stage 2 — Noise-Filtered Structural Diff (`0` tokens):** Normalizes punctuation, whitespace, dates, clocks, and UTM tracking ([`normalize.py`](backend/app/diff/normalize.py), [`noise.py`](backend/app/diff/noise.py)), aligns blocks deterministically ([`align.py`](backend/app/diff/align.py)), and scores materiality ([`materiality.py`](backend/app/diff/materiality.py)) against a `0.45` cutoff. If nothing material crosses `0.45`, the run stops cleanly at **0 LLM tokens**.
3. **Stage 3 — Signal Classification & Verbatim Verification (Free LLM Call #1):** Sends only changed chunks inside `<competitor_data>` delimiters to the free-tier router ([`router.py`](backend/app/llm/router.py)), validates strict Pydantic JSON ([`schemas.py`](backend/app/llm/schemas.py)) including a required `"Why you might ignore this"` counter-interpretation, verifies every `before_quote` and `after_quote` against the source diff ([`verifier.py`](backend/app/llm/verifier.py)), and overwrites chunk provenance deterministically in Python.
4. **Stage 4 — Mandatory Human Checkpoint: The Strategic Stance Gate (`0` tokens):** Transitions the state machine ([`state_machine.py`](backend/app/core/state_machine.py)) into `AWAITING_HUMAN_REVIEW`. Calling `POST /api/runs/{id}/synthesize` before every signal has a valid verdict, strategic stance (for material threats), and 20–280 character rationale returns **HTTP `409 Conflict`**. In the UI ([`Gate.tsx`](frontend/src/pages/Gate.tsx)), founders log a blind gut call first, inspect the AI claim beside the counter-interpretation, confirm any unverified quotes manually, and have no bulk `"Approve All"` shortcut.
5. **Stage 5 — Stance-Conditioned Synthesis & Audit Chain (Free LLM Call #2 or Template Fallback):** Consumes only founder-approved signals, stances, and rationales ([`orchestrator.py`](backend/app/core/orchestrator.py)) to draft sales battlecards and landing-page copy (`DRAFT` until accepted, edited, or rejected individually), or falls back to deterministic Jinja2 templates ([`template_synth.py`](backend/app/llm/template_synth.py)) at `0` tokens. Every state change, LLM attempt, PII count, and human rationale appends to a SHA-256 hash-chained ledger ([`audit.py`](backend/app/core/audit.py)).

---

## Synthetic Demo Scenarios

All three built-in scenarios use the fictional agency SaaS product **Tallyflow** (€49/month flat pricing up to 25 members, no per-seat fees) against fictional competitors on RFC 2606 `.example` domains:

| Scenario | Competitor & URLs | What changes (T-1 → T0) | Golden Diff Output |
|---|---|---|---|
| `s1_pricing_overhaul` | **Checkwise** (`https://checkwise.example/pricing`) | Shrinks Free tier (5 → 3 users), launches €5 Starter tier, raises Team (€8 → €10) with `AI client reports (beta)`, renames Business to Scale (€15 → €18 + SSO/Talk to sales), hides footer/cookie/relative-time noise | `16` material chunks, `1` minor chunk (`short_circuit: false`) |
| `s2_enterprise_pivot` | **Cadenza HQ** (`https://cadenzahq.example/`, `https://cadenzahq.example/pricing`) | Drops Free tier, shifts homepage from startup async standups to enterprise ops + `Book a demo` + SOC 2/SCIM, raises Pro (€6 → €9 annual, 10-seat min), adds Custom Enterprise tier | `32` material chunks, `3` minor chunks (`short_circuit: false`) |
| `s3_noise_only` | **Pulsegrid** (`https://pulsegrid.example/`) | 11 cosmetic edits: footer copyright year, cookie banner text, UTC clock, relative deploy time, curly quotes, double whitespace, UTM tracking, nav order, CSRF token, hashed JS bundle, en-dash | `0` material chunks, `2` minor chunks (**`short_circuit: true`**, `0` LLM tokens) |

---

## Verification, Testing & Audit Chain CLI

Run these checks locally from the repository root:

```bash
# Lint backend (Ruff check + format check) and frontend (ESLint)
make lint

# Run full unit, golden, and integration test suites (backend Pytest + frontend Vitest)
make test

# Run deterministic golden diff regression tests for S1, S2, and S3
make golden

# Strict Python static type checking across backend/app/
cd backend && uv run mypy --strict app/ && cd ..

# Production TypeScript check and Vite bundle build
cd frontend && npm run build && cd ..

# Verify the SHA-256 hash chain on any exported audit.json file
python3 scripts/verify_audit.py path/to/audit.json

# Measure deterministic token baseline savings across S1–S3 (0 LLM tokens)
cd backend && uv run python ../scripts/naive_token_baseline.py --scenario all && cd ..

# Verify committed replay fixtures match the current classify_v1 prompt hash
cd backend && uv run pytest tests/unit/test_replay_prompt_hash.py && cd ..
```

---

## HETIC 2026 Rule Compliance Summary

| Rule | Requirement | How RivalDiff enforces it | Code / Verification |
|---|---|---|---|
| **R1.1 & R1.2** | Equal Access AI (`€0.00` runtime; free-tier / open-weight models only) | Startup policy gate rejects paid-only hosts (`api.openai.com`, `api.anthropic.com`), non-zero pricing, or non-`:free` OpenRouter models; zero paid SDKs in `pyproject.toml` | [`llm_providers.yaml`](backend/app/config/llm_providers.yaml), [`registry.py`](backend/app/llm/registry.py), [`test_free_only_policy.py`](backend/tests/unit/test_free_only_policy.py) |
| **R1.3** | Development-time AI disclosure | Every dev-time AI assistant, model, target scope, and verification check is logged | [`docs/ai-disclosure.md`](docs/ai-disclosure.md) |
| **R1.4** | Zero committed or logged secrets | Empty `.env.example`, `gitleaks` CI/pre-commit hooks, structlog secret redaction, and browser-memory-only BYOK keys | [`.env.example`](.env.example), [`redaction.py`](backend/app/core/redaction.py), [`byok.ts`](frontend/src/lib/byok.ts), [`test_redaction.py`](backend/tests/unit/test_redaction.py), [`byok.test.tsx`](frontend/src/tests/byok.test.tsx) |
| **R2.1 & R2.2** | Mandatory human checkpoint + verbatim reasoning/citations | Hard server-side pause (`HTTP 409` before gate completion), blind-first gut capture, counter-interpretations, deterministic quote verifier, and unverified-quote gating | [`state_machine.py`](backend/app/core/state_machine.py), [`verifier.py`](backend/app/llm/verifier.py), [`Gate.tsx`](frontend/src/pages/Gate.tsx), [`test_gate_enforcement.py`](backend/tests/integration/test_gate_enforcement.py), [`gate.test.tsx`](frontend/src/tests/gate.test.tsx) |
| **R3.1–R3.3** | GDPR, public B2B pages, `robots.txt`, synthetic fixtures | Synthetic `.example` fixtures shipped in repo; live and pasted runs enforce `denylist.yaml`, hop-by-hop SSRF IP pinning (`url_guard.py`), RFC 9309 `robots.py`, zero-cookie `fetcher.py`, and pre-storage PII redaction (`pii.py`) | [`demo/scenarios/`](demo/scenarios), [`denylist.yaml`](backend/app/config/denylist.yaml), [`url_guard.py`](backend/app/ingest/url_guard.py), [`robots.py`](backend/app/ingest/robots.py), [`fetcher.py`](backend/app/ingest/fetcher.py), [`pii.py`](backend/app/ingest/pii.py) |
| **R4.1 & R4.2** | Higher-ed 18+ team (2–4 students), built in window, third-party credits | Team roster + 18+ confirmation below; template and open-source licenses cataloged | [`#team`](#team), [`THIRD_PARTY.md`](THIRD_PARTY.md) |

---

## Crawling Policy

RivalDiff only inspects public B2B product, pricing, positioning, and changelog pages at a founder's explicit request. For live public URL fetching, RivalDiff operates under these hard bounds:

- **Honest identification:** Identifies itself as `RivalDiffBot/1.0 (+https://github.com/rivaldiff/rivaldiff#crawling-policy)` and never spoofs browser User-Agent strings.
- **RFC 9309 `robots.txt` compliance:** Checks `https://<host>/robots.txt` before every fetch (`4xx` permits fetching per RFC 9309; `5xx`, timeouts, or `Disallow` rules block the URL and offer manual text paste instead).
- **Minimal request footprint:** At most `1` HTTP `GET` per URL per run, at least `1` second between requests to the same host, maximum `3` URLs per run, `2 MB` max body, and IP rate limits enforced by `slowapi`.
- **No private data, cookies, or bot-wall bypass:** Sends no `Cookie` headers, never logs into private accounts, stops immediately without retrying when HTTP `403`/`429`/`503` challenge markers appear, blocks social/personal-profile domains (`linkedin.com`, `/team`, `/careers`, `/author/`), and scrubs incidental email/phone/handle strings before storage or LLM prompts.

Site owners who want to block automated page checks from RivalDiff can add this rule to their `robots.txt`:

```text
User-agent: RivalDiffBot
Disallow: /
```

---

## Repository Structure & Build Status

```text
RivalDiff/
├── .github/workflows/      # ci.yml (lint/type/test/gitleaks/audit) & e2e.yml (Playwright smoke on main)
├── backend/
│   ├── Dockerfile          # Python 3.12-slim non-root container for API / Render free tier
│   ├── app/
│   │   ├── api/            # FastAPI routers: health, demo, runs, gate, synthesis
│   │   ├── config/         # noise_rules.yaml, lexicon.yaml, llm_providers.yaml, denylist.yaml
│   │   ├── core/           # state_machine.py, orchestrator.py, audit.py, telemetry.py, redaction.py, ratelimit.py
│   │   ├── db/             # 9 SQLModel tables + repository + 7-day TTL purge
│   │   ├── diff/           # 0-token normalizer, noise masks, aligner, materiality scorer
│   │   ├── export/         # Jinja2 templates for audit.md and battlecard.md
│   │   ├── ingest/         # url_guard.py, robots.py, fetcher.py, pii.py, extractor.py, demo_loader.py
│   │   └── llm/            # Free-only provider registry, resilient router, citation verifier, templates
│   └── tests/              # Unit (SSRF, robots, bot-wall, PII, prompt-hash), golden diff (S1-S3), integration
├── frontend/
│   ├── Dockerfile          # Multi-stage Node 20 -> Nginx 1.27 Alpine SPA container
│   ├── nginx.conf          # Reverse proxy for /api, /healthz, /readyz + security headers
│   └── src/
│       ├── components/     # Stepper, FrugalityMeter, DiffView, SignalCard, CounterInterpretation, StanceSelector, RationaleInput, DraftCard, ByokModal
│       ├── lib/            # Typed API client, Zod mirror schemas, memory-only BYOK context, formatters
│       ├── pages/          # Setup, Progress, NoChange, Gate, Outputs, Audit
│       └── tests/          # Vitest specs (app, byok, gate, outputs, phase6)
├── e2e/                    # Playwright E2E smoke suite (S1 replay, HTTP 409 check, draft review, verify_audit.py)
├── demo/scenarios/         # Shared HTML fixtures + S1 (Checkwise), S2 (Cadenza HQ), S3 (Pulsegrid)
├── docs/                   # judge-quickstart.md, ai-disclosure.md (diagrams & reports land in Phase 8)
├── scripts/                # verify_audit.py, record_replay.py, naive_token_baseline.py, export_diagram.sh
├── docker-compose.yml      # api, web, and optional ollama profile
├── render.yaml             # Render Blueprint (Frankfurt, free tier)
├── vercel.json             # Vercel Hobby SPA rewrites + CSP/security headers
├── blueprint.md            # Full 12-section architecture & verification spec
├── Phase.md                # 10-phase implementation roadmap & subagent delegation plan
├── THIRD_PARTY.md          # Open-source dependencies, container images, Vite template notice, and licenses
├── Makefile                # dev, lint, test, golden, diagram, replay-record, measure targets
├── .env.example            # Blank environment variable template (zero secrets)
└── LICENSE                 # MIT License
```

### Current Roadmap Status

| Phase | Scope | Status | Reference |
|---|---|---|---|
| **Phases 0–4** | Repo bootstrap, CI guardrails, `S1`–`S3` fixtures, 0-token diff engine, free-only LLM router/verifiers, SQLite/gate/audit API, and 4-screen React SPA | Implemented and verified locally | [`Phase.md`](Phase.md), [`HANDOFF.md`](HANDOFF.md) |
| **Phase 5** | Containerization (`backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`), €0.00 `render.yaml`/`vercel.json` configs, replay/baseline/diagram scripts, `test_replay_prompt_hash.py`, Playwright E2E suite & `e2e.yml`, `docs/judge-quickstart.md` | Implemented (awaiting human-only Render/Vercel dashboard linking & live free-key `s1`/`s2` `replay_call1.json` commits for green `e2e.yml` on `main`) | [`Phase.md`](Phase.md), [`docs/judge-quickstart.md`](docs/judge-quickstart.md) |
| **Phase 6** | Live URL SSRF guard (`url_guard.py`, `denylist.yaml`), RFC 9309 `robots.txt`, zero-cookie `fetcher.py` & bot-wall stop, `pii.py` scrubber, stored/pasted baselines, Phase 6 frontend states (`Setup`/`Progress`/`Gate`), and prompt freeze (`v0.9`) | Implemented and verified locally (live free-key `s1`/`s2` `replay_call1.json` recording & Render/Vercel dashboard setup remain human-only) | [`Phase.md`](Phase.md), [`docs/ai-disclosure.md`](docs/ai-disclosure.md) |
| **Phases 7–9** | Optional P1 features, exported Mermaid architecture diagrams (`docs/architecture.{mmd,svg,png}`), measured `Time-Saved Report`, `Human Judgment` & `Responsible AI` docs, Devpost copy & ≤ 3-min demo video | Scheduled | [`Phase.md`](Phase.md), [`blueprint.md`](blueprint.md) |

> **Human-only prerequisites for live deployment & `e2e.yml` on `main`:**
> 1. Link this repository in the Render (`render.yaml`) and Vercel (`vercel.json`) dashboards and configure secret env vars (`GROQ_API_KEY`, `GEMINI_API_KEY`, optional `OPENROUTER_API_KEY`, `CORS_ALLOWED_ORIGINS`, `VITE_API_BASE_URL`).
> 2. Record and commit genuine live free-tier Call #1 replay fixtures via `python3 scripts/record_replay.py --scenario s1` and `--scenario s2` (`e2e.yml` on `main` requires `demo/scenarios/s1_pricing_overhaul/replay_call1.json` to exist).

---

## Third-Party Attribution & References

All pre-existing open-source code, templates, and tools used in RivalDiff are cataloged with their licenses in [`THIRD_PARTY.md`](THIRD_PARTY.md). No proprietary SDKs (`openai`, `anthropic`, or paid SaaS wrappers) are included.

- **Project Template:** The frontend build and React-TypeScript entry scaffold in [`frontend/`](frontend) derive from the official `npm create vite@latest` `react-ts` template (MIT License), adapted for RivalDiff.
- **Backend Open-Source Stack ([`backend/pyproject.toml`](backend/pyproject.toml)):** `FastAPI` (MIT), `Uvicorn` (BSD-3-Clause), `Pydantic` & `pydantic-settings` (MIT), `HTTPX` & `HTTPCore` (BSD-3-Clause), `BeautifulSoup4` (MIT), `lxml` (BSD-3-Clause), `RapidFuzz` (MIT), `Tiktoken` (MIT), `Jinja2` (BSD-3-Clause), `SQLModel` (MIT), `SlowAPI` (MIT), `Structlog` (MIT / Apache-2.0), `PyYAML` (MIT), alongside dev/verification libraries `Pytest` (MIT), `pytest-asyncio` (Apache-2.0), `respx` (BSD-3-Clause), `Hypothesis` (MPL-2.0), `Ruff` (MIT), `Mypy` (MIT), and `pip-audit` (Apache-2.0).
- **Frontend Open-Source Stack ([`frontend/package.json`](frontend/package.json)):** `React` & `React DOM` (MIT), `React Router DOM` (MIT), `TanStack Query` (MIT), `Zod` (MIT), `Radix UI` primitives (`react-dialog`, `react-radio-group`, `react-tooltip`, MIT), `Tailwind CSS` (MIT), `Vite` (MIT), `TypeScript` (Apache-2.0), `Vitest` (MIT), `@testing-library/react` & `@testing-library/jest-dom` (MIT), `jsdom` (MIT), and `ESLint` (MIT).
- **E2E & Container Stack ([`e2e/package.json`](e2e/package.json), [`docker-compose.yml`](docker-compose.yml)):** `@playwright/test` (Apache-2.0), base container images `python:3.12-slim` (Debian / PSF), `node:20-alpine` (MIT / Alpine), `nginx:1.27-alpine` (BSD-2-Clause), `ghcr.io/astral-sh/uv` (MIT / Apache-2.0), and optional `ollama/ollama` (MIT).
- **Standards & Tooling:** RFC 9309 (Robots Exclusion Protocol), RFC 2606 (Reserved `.example` DNS domains), `gitleaks` (MIT), `pre-commit` (MIT), and `@mermaid-js/mermaid-cli` (MIT).
- **AI Assistance Disclosure:** All development-time AI assistants and runtime free-tier/open-weight models are listed in [`docs/ai-disclosure.md`](docs/ai-disclosure.md).

---

## Team

Built for the **AI Agents for Founders Challenge — HETIC 2026** (submission window: **Nov 16 – Dec 18, 2026**, deadline **Dec 18, 2026 at 17:00 CET**).

**Eligibility confirmation:** All team members are higher-education students aged **18+** enrolled in the 2026–2027 academic year, collaborating in a 2–4 person team. All source code, synthetic fixtures, and documentation were authored within the official hackathon window, with pre-existing open-source libraries declared in [`THIRD_PARTY.md`](THIRD_PARTY.md).

| Role | Primary Ownership (`blueprint.md §12.1`) | Member / Institution |
|---|---|---|
| **Member A — Lead Architect / DevOps** | FastAPI skeleton, SSRF/robots/fetcher, CI/CD, Docker, Render & Vercel deploys, live URL E2E | Higher-ed student (18+), HETIC Paris — complete with legal name before final Devpost freeze |
| **Member B — Backend Diff & LLM Engineer** | HTML extractor, 0-token structural diff & golden suite, free-tier LLM router, citation verifier, telemetry | Higher-ed student (18+), HETIC Paris — complete with legal name before final Devpost freeze |
| **Member C — Frontend & Gate UX Engineer** | 4-screen React SPA, Frugality Meter, blind-first Strategic Stance Gate, accessibility, demo video capture | Higher-ed student (18+), HETIC Paris — complete with legal name before final Devpost freeze |
| **Member D — QA, Eval & Docs Lead** | Scenario HTML fixtures, injection/golden QA, timed user study, architecture diagram, Devpost deliverables | Higher-ed student (18+), HETIC Paris — complete with legal name before final Devpost freeze |

---

## License

Released under the **MIT License** — see [`LICENSE`](LICENSE).
