# AI Disclosure Statement

RivalDiff uses free-tier and open-weight models at runtime for signal classification (Call #1) and stance-conditioned synthesis (Call #2). Fetching, HTML extraction, PII redaction, noise masking, block alignment, materiality scoring, citation verification, and the Strategic Stance Gate run in deterministic Python at 0 tokens.

No paid API, paid plan or credits are used at runtime; enforced by `test_free_only_policy.py`.

## Runtime Models

> **Benchmark status:** Live token medians, p90 values, fallback rates, and `% tokens saved` per scenario are **pending Phase 8 execution** of `scripts/measure_runs.py` (`make measure`). Until Phase 8 runs, expected bounds are governed by the Design Envelope below.

| Model | Provider | Role in RivalDiff | Plan | Calls per run | Tokens per run |
|---|---|---|---|---|---|
| `openai/gpt-oss-120b` (open-weight) | Groq | Primary for Call #1 (classification) and Call #2 (synthesis) | Groq free tier | 0–2 | Pending Phase 8 `measure_runs.py` (`§8.5`) |
| `gemini-3.1-flash-lite` | Google AI Studio | Fallback #1 for Call #1 and Call #2 (best S1 grounding in Dec 2026 recordings) (replaces retired `gemini-2.5-flash`) | Free tier (unpaid) | 0 unless fallback | Pending Phase 8 `measure_runs.py` (fallback runs) |
| `gemini-3.5-flash-lite` | Google AI Studio | Fallback #2 for Call #1 and Call #2 (replaces retired `gemini-2.5-flash-lite`) | Free tier (unpaid) | 0 unless fallback | Pending Phase 8 `measure_runs.py` (fallback runs) |
| `qwen/qwen3-32b` (open-weight) | Groq | Fallback #3 | Groq free tier | 0 unless fallback | Pending Phase 8 `measure_runs.py` (fallback runs) |
| `meta-llama/llama-3.3-70b-instruct:free` (open-weight) | OpenRouter | Optional fallback (off in production) | `:free` model | 0 | — |
| `qwen3:8b` (open-weight) | Ollama (local) | Self-host option | Local, open-weight | 0–2 | Reported by local Ollama usage |
| — | — | Stages 1, 2, 4, citation verifier, synthesis validators, and template fallback | Deterministic Python | 0 | 0 |

### Provider Free-Tier Limits Verification

> **Status:** Pending human verification on Day 0 / Day 8 against live Groq, Google AI Studio, and OpenRouter provider consoles. Verified limits and data-use clauses will be recorded here with the check date before submission.

## Design Envelope (Hard Caps and Expected Ranges Before Measurement)

From `blueprint.md §8.6` (hard caps enforced in `backend/app/core/telemetry.py` and `backend/app/llm/router.py`):

| Item | Hard cap (enforced) | Expected range (design estimate, replaced by measured medians on Day 8) |
|---|---|---|
| Call #1 input | 5,000 tokens | 1,500–3,000 (≈ 900 fixed prompt + 100 positioning + 40–60 per chunk) |
| Call #1 output (incl. reasoning) | 2,000 | 800–1,600 |
| Call #2 input | 4,000 | 1,200–2,500 |
| Call #2 output | 2,500 | 1,000–2,000 |
| Calls per run | 2 | S1/S2 full run: 2 · all signals dismissed: 1 · S3: 0 |
| Tokens per full run | 13,500 | ≈ 4,500–9,000 |
| Cost per run | €0.00 | €0.00 |

## Development-Time AI (Declared per Rule R1.3)

| Tool | Used by | Used for | How output was reviewed |
|---|---|---|---|
| Antigravity agent (Claude & Gemini models) | team lead | drafting and validating `blueprint.md` and `Phase.md` (architecture, specs, sprint & phase roadmap) | reviewed and edited by all team members on Dec 8–9, 2026 |
| Antigravity / Teamwork orchestrator and specialist subagents (Claude & Gemini models) | engineering team | Phase 0 root scaffolding, CI workflow, secret-redaction policy skeleton, and React/Vite frontend shell | Verified with `ruff`, `mypy --strict`, `pytest`, `eslint`, `vitest`, `vite build`, and manual review against `blueprint.md` |
| Antigravity / Teamwork specialist subagents (Claude & Gemini models) | engineering team | Phase 1 synthetic HTML scenario fixtures, YAML noise/lexicon rules, deterministic extractor, and diff engine (zero-token Python) | Verified with Hypothesis property tests, unit tests (`test_normalize`, `test_noise`, `test_extractor`, `test_materiality`), and frozen S1–S3 golden diffs |
| Antigravity agent (Gemini model) | engineering team | Phase 2 free-only provider registry, resilient HTTP router/breaker/chaos, Pydantic schemas, prompt sketches, citation verifier, synthesis validators, template fallback, and telemetry | Verified with `make lint`, `mypy --strict` (`31` files), and `101` passing pytest unit/golden/`respx` chaos/injection tests |
| Antigravity coordinator + specialist `phase3_worker` subagents (Gemini models) | engineering team | Phase 3 SQLite 9-table persistence, state machine, SHA-256 audit hash chain, Jinja2 exports, 5-stage orchestrator, FastAPI gate/runs/synthesis/health/demo APIs, and E2E integration tests | Verified with `make lint` (`68` backend files), `mypy --strict app/` (`44` files), `114` passing pytest tests, and `scripts/verify_audit.py` |
| Antigravity Teamwork orchestrator and specialist subagents (`Neon Medium`/`flash`, `Neon High`/`inherit`, `Carbon High`/`pro` Gemini models) | engineering team | Phase 4 4-screen React SPA (`Setup`, `Progress`, `NoChange`, blind-first `Gate`, `Outputs`, `Audit`), Zod schemas, memory-only BYOK context/modal, Frugality Meter, Vite proxy, and React component/gate/BYOK/outputs tests | Verified with `make lint`, `npm run lint && npm run test && npm run build` (`4` Vitest files, `19` passing tests), `114` passing pytest tests, live S1/S2/S3 backend E2E walkthroughs + `48` Zod-validated payloads, and independent Gate 2 review/challenge |
| Antigravity agent (Gemini models) | engineering team | Authoring root `README.md` (60-second quickstart, 4 zero-cost modes, pipeline overview, HETIC rule matrix, crawling policy, third-party attribution, and team eligibility framing) | Verified against `blueprint.md`, `Phase.md`, `THIRD_PARTY.md`, `demo/scenarios/*/scenario.json`, automated markdown/link/secret checks, and `make lint` |
| Antigravity Teamwork orchestrator and specialist subagents (Gemini models) | engineering team | Phase 5 containerization (`backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `docker-compose.yml`), €0.00 `render.yaml`/`vercel.json` hosting configs, `record_replay.py`/`naive_token_baseline.py`/`export_diagram.sh` scripts, `test_replay_prompt_hash.py` & `test_phase5_scripts.py`, Playwright `e2e/` smoke suite & `e2e.yml`, `docs/judge-quickstart.md`, and Phase 5 `README.md`/`THIRD_PARTY.md` updates | Verified against `blueprint.md` and `Phase.md` via `make lint`, `pytest` (incl. `test_replay_prompt_hash.py` and `test_phase5_scripts.py`), `npm run test && npm run build`, static config/TypeScript validation, and placeholder/secret scans |
| Antigravity Teamwork orchestrator and specialist subagents (Claude & Gemini models) | engineering team | Phase 6 live URL ingestion (`denylist.yaml`, `url_guard.py` SSRF & IP pinning, RFC 9309 `robots.py`, zero-cookie `fetcher.py` & bot-wall stop, `pii.py` redactor), stored/pasted baseline orchestration (`orchestrator.py`, `routes_runs.py`, `repo.py`), Phase 6 frontend states (`schemas.ts`, `Setup.tsx`, `Progress.tsx`, `Gate.tsx`) with Operate-mode UI polish, unit/integration tests (`test_url_guard_ssrf.py`, `test_robots_policy.py`, `test_pii_redaction.py`, `test_bot_wall.py`, `test_phase6_live_ingest.py`, `phase6.test.tsx`), and Phase 6 docs (`README.md`, `THIRD_PARTY.md`, `docs/ai-disclosure.md`) | Verified with `ruff`, `mypy --strict app/`, `pytest` (incl. `test_replay_prompt_hash.py` and `test_injection_fixture.py`), `npm run lint && npm run test && npm run build`, and placeholder/compliance checks |

## Third-Party Code

All runtime and development open-source libraries are declared in [`THIRD_PARTY.md`](../THIRD_PARTY.md) and used under their respective licenses (`MIT`, `BSD-3-Clause`, `Apache-2.0`, `PSF`, `MPL-2.0`).

- Frontend application scaffold derives from the `npm create vite@latest` React-TypeScript (`react-ts`) template — pre-existing open-source, used under its MIT licence.
- Every Python and Node dependency is pre-existing open-source, used under its licence as listed in [`THIRD_PARTY.md`](../THIRD_PARTY.md).
