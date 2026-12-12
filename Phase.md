# RivalDiff — Agent Build Phases (`Phase.md`)

> **Execution roadmap for AI coding agents and the HETIC 2026 engineering team.**
> Single source of truth for schemas, prompts, fixtures, and compliance rules: [blueprint.md](file:///Users/leonhardaudie/RivalDiff/blueprint.md).
> Hard hackathon deadline: **Fri Dec 18, 2026, 17:00 CET** · Internal submission target: **12:00 CET** · Code freeze: **Thu Dec 17, 2026, 18:00 CET**.

---

## Agent Operating Protocol

1. **Check state first:** Read `HANDOFF.md` before writing code to confirm the active phase, repository status, and last passing checks.
2. **One phase at a time:** A single autonomous agent executes sequentially `Phase 0 → Phase 1 → … → Phase 9` (`Phase 7` is conditional). In a 2–4 person team, `Phase 1`, `Phase 2`, and mock-backed UI work in `Phase 4` may run in parallel; merge to `main` daily at `19:00 CET`.
3. **Load only the pointers you need:** Before starting Phase `N`, read only the `blueprint.md` sections listed under that phase's **Blueprint Pointers** so context stays focused on the active specification.
4. **Enforce the 4 Non-Negotiable Guardrails on every PR:**
   - **Equal Access AI (€0.00 runtime):** Configure exclusively `tier: free` or `tier: open_weight_local` providers with `price_per_mtok_eur: 0`. Paid hosts (`api.openai.com`, `api.anthropic.com`) are blocked at startup and in CI; OpenRouter model IDs must end in `:free`; use raw `httpx` REST instead of paid vendor SDKs.
   - **Server-Enforced Human Gate:** `AWAITING_HUMAN_REVIEW` is a hard pause. `POST /api/runs/{id}/synthesize` returns HTTP `409` from any state other than `DECISIONS_SUBMITTED` and reads approved signals strictly from SQLite (`verdict='material_threat'`), never from the HTTP body.
   - **Public B2B / GDPR / `robots.txt`:** Process public B2B product, pricing, and changelog pages only. Enforce SSRF checks (including on redirects), domain/path denylists, testimonial/author removal, PII regex redaction, RFC 9309 `robots.txt` compliance, and zero login/cookie/bot-wall bypasses.
   - **Zero Secrets:** Keep `.env.example` as empty variable names only. Store BYOK keys solely in browser memory and request headers (stripped from `request.scope` before logging and redacted by `structlog`). Keep `gitleaks` at 0 findings.
5. **Respect the Human-Only boundary:** Whenever a phase lists **Human-Only Actions** (free provider sign-ups, checking live quota/data terms, recruiting/running external benchmark participants `P1–P3`, recording the ≤3:00 video, submitting on Devpost), pause and request human completion rather than fabricating values.
6. **Stop at every Exit Gate:** Run every verification command listed in the phase's **Exit Gate**, confirm all assertions pass, record any AI coding tool used in `docs/ai-disclosure.md`, and save a checkpoint to `HANDOFF.md` via `python3 ~/.agent-team/handoff.py` before starting the next phase.
7. **Delegate via subagents by task complexity:** The primary agent (coordinator) spawns focused subagents with disjoint file ownership and exact `blueprint.md §` pointers using the model tier table below, while the coordinator retains ownership of integration, Exit Gate execution, and `HANDOFF.md` updates.

---

## Subagent Delegation & Model Tiering (Dev-Time Only)

| Complexity Tier | Subagent Model | Use For |
|---|---|---|
| **Complex** | `Carbon (High)` | High-invariant core logic: diff alignment & materiality (`align.py`, `materiality.py`), free-only policy & resilient LLM router/circuit-breaker (`router.py`, `verifier.py`, `synthesis_validators.py`), server-enforced state machine & SHA-256 audit chain (`state_machine.py`, `orchestrator.py`, `audit.py`, `routes_gate.py`), blind-first Strategic Stance Gate UX (`Gate.tsx`), SSRF/redirect/bot-wall security (`url_guard.py`, `fetcher.py`), chaos/gate/security tests, and final release/compliance audits. |
| **Moderate** | `Neon (High)` | Standard feature modules & integration: FastAPI CRUD routes, SQLModel persistence, HTML extractor/normalizer/noise pipeline, provider HTTP adapters, telemetry & benchmark scripts, React screens (`Setup`, `Progress`, `Outputs`, `Audit`, `FrugalityMeter`, `ByokModal`), Docker/Render/Vercel configs, Playwright E2E, and core technical docs. |
| **Easy** | `Neon (Medium)` | Boilerplate & structured authoring: repo scaffolding, `.gitignore`/`.env.example`/`LICENSE`/`THIRD_PARTY.md`, YAML config tables, synthetic HTML scenario fixtures from `blueprint.md` tables, Jinja2 copy/export templates, presentational UI badges/banners, CSV headers, French docs (`docs/fr/`), and link/lint checks. |

**Subagent Rules:**
- **Parallelize only on disjoint files:** Launch parallel subagents only when their file lists do not overlap; run dependent subagents sequentially.
- **Scope every brief:** Pass exact file paths to create/modify, exact `blueprint.md §` pointers, and the exact local test/lint command the subagent must run before reporting back.
- **Coordinator owns gates & state:** Subagents return findings/patches; only the primary coordinator marks a phase Exit Gate green, updates `docs/ai-disclosure.md`, and writes `HANDOFF.md`.
- **Dev-time only (HETIC Rule R1.1 / R1.3):** `Carbon (High)`, `Neon (High)`, and `Neon (Medium)` are development-time coding assistants only — declare them in `docs/ai-disclosure.md` (`§11.3` Development-time AI). RivalDiff's runtime stays strictly free-tier / open-weight (`€0.00`).

---

## Phase Dependency & Sprint Overview

| Phase | Name | Tier | Sprint Days | Depends On | Milestone | Subagent Tiers | Blueprint Pointers |
|---|---|---|---|---|---|---|---|
| Phase 0 | Workspace Bootstrap, Policy Skeleton & CI Guardrails | `P0` | Day 0 (Dec 8) | None | Repo Live | `Neon (Medium)`, `Neon (High)` | `§1.4`, `§3.1`, `§3.3`, `§3.4`, `§3.7`, `§10.7`, `§12.3` |
| Phase 1 | Synthetic Demo Scenarios & Deterministic Diff Engine | `P0` | Days 1–2 (Dec 9–10) | Phase 0 | Diff Engine Frozen | `Neon (Medium)`, `Neon (High)`, `Carbon (High)` | `§4.1`–`§4.8`, `§7.2`–`§7.6` |
| Phase 2 | Free-Tier LLM Registry, Resilient Router, Schemas & Guardrails | `P0` | Days 1–4 (Dec 9–12) | Phase 0, Phase 1 (chunks/schemas) | Router Verified | `Neon (Medium)`, `Neon (High)`, `Carbon (High)` | `§5.1`–`§5.15`, `§6.3`, `§8.1`–`§8.3`, `§8.6` |
| Phase 3 | Backend State Machine, SQLite, Hard-Pause Gate API & Audit Chain | `P0` | Days 3–4 (Dec 11–12) | Phases 1–2 | **M1 Backend** | `Neon (Medium)`, `Neon (High)`, `Carbon (High)` | `§2.2`–`§2.4`, `§3.5`–`§3.6`, `§5.4`, `§6.3`, `§6.6`–`§6.8` |
| Phase 4 | Frontend Core Experience: Setup, Progress, Gate, Outputs & Audit | `P0` | Days 1–5 (Dec 9–13) | Phase 3 (mockable early) | **M1/M2 Frontend** | `Neon (Medium)`, `Neon (High)`, `Carbon (High)` | `§6.1`–`§6.5`, `§7.1`, `§7.7`, `§8.4` |
| Phase 5 | Packaging, Free-Tier Deployment, E2E Smoke & Frozen Replays | `P0` | Days 5–6 (Dec 13–14) | Phases 3–4 | **M2 Deployed** | `Neon (Medium)`, `Neon (High)` | `§3.2`, `§3.7`, `§7.1`, `§7.8`, `§11.1` |
| Phase 6 | Live URL Ingestion, SSRF/GDPR Defenses, `robots.txt` & Prompt Freeze | `P0` | Days 6–7 (Dec 14–15) | Phase 5 | **M3 P0 Complete (`v0.9`)** | `Neon (Medium)`, `Neon (High)`, `Carbon (High)` | `§4.1`, `§5.13`–`§5.14`, `§10.1`–`§10.7`, `§12.3` |
| Phase 7 | P1 Stretch Features (Conditional) | `P1` | Day 8 (Dec 16) | Phase 6 + M2/M3 on time | Optional Hardening | `Neon (Medium)`, `Neon (High)` | `§3.2`, `§5.1`, `§7.8`, `§10.3`, `§10.5`, `§12.2`, `§12.4` |
| Phase 8 | Telemetry Measurement, Benchmark Tooling & All 9 Devpost Deliverables | `P0` | Days 7–9 (Dec 15–17) | Phase 6 | **Feature Freeze (Dec 16 20:00)** | `Neon (Medium)`, `Neon (High)`, `Carbon (High)` | `§2.1`, `§6.8`, `§8.5`, `§9.1`–`§9.10`, `§10.8`, `§11.1`–`§11.5` |
| Phase 9 | Code Freeze, Clean-Room Verification & Final Submission | `P0` | Days 9–10 (Dec 17–18) | Phase 8 | **Code Freeze / Submit** | `Neon (Medium)`, `Neon (High)`, `Carbon (High)` | `§11.5`–`§11.6`, `§12.5`–`§12.6` |

---

## Phase 0 — Workspace Bootstrap, Policy Skeleton & CI Guardrails

- **Tier & Schedule:** `P0` · Day 0 (Tue Dec 8, evening) · Depends on: None
- **Goal:** Stand up the exact repository skeleton, pinned toolchains, secret-redacting logging, `/healthz` liveness endpoint, and green CI pipeline before writing domain logic.

### Blueprint Pointers
Read `blueprint.md` sections `§1.4`, `§3.1`, `§3.3`, `§3.4`, `§3.7`, `§10.7`, and `§12.3` (Day 0).

### Files to Create / Modify
- Root: `LICENSE` (MIT), `.gitignore`, `.env.example`, `.pre-commit-config.yaml`, `Makefile`, `THIRD_PARTY.md`, `.github/workflows/ci.yml`
- Backend: `backend/pyproject.toml`, `backend/app/{__init__.py, main.py, settings.py, core/__init__.py, core/redaction.py, api/__init__.py, api/routes_health.py}`, `backend/tests/unit/test_redaction.py`
- Frontend: `frontend/{package.json, vite.config.ts, index.html, tsconfig.json, tailwind.config.js}`, `frontend/src/{main.tsx, App.tsx}`

### Subagent Delegation
- `Neon (Medium)` [parallel]: Root scaffolding (`LICENSE`, `.gitignore`, `.env.example`, `.pre-commit-config.yaml`, `Makefile`, `THIRD_PARTY.md`) and `frontend/` Vite + Tailwind + route-stub shell.
- `Neon (High)` [parallel]: `backend/pyproject.toml`, `settings.py`, `core/redaction.py` + `test_redaction.py`, `routes_health.py`, `main.py`, and `.github/workflows/ci.yml`.

### Build Steps
1. Create the directory structure defined in `§3.3` and initialize `THIRD_PARTY.md` with pre-existing OSS libraries and Vite template attribution (`R4.2`).
2. Populate `.env.example` with empty variable names only (`§3.4`), `.gitignore` (`.env`, `*.db`, `node_modules`, `dist`, `__pycache__`, `.venv`), and `.pre-commit-config.yaml` (`gitleaks`, `ruff`, `prettier`).
3. Configure `backend/pyproject.toml` with Python 3.12 dependencies (`fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `httpx`, `beautifulsoup4`, `lxml`, `rapidfuzz`, `tiktoken`, `jinja2`, `sqlmodel`, `slowapi`, `structlog`, `pyyaml`, plus dev tools `pytest`, `pytest-asyncio`, `respx`, `hypothesis`, `ruff`, `mypy`) and lock dependencies (`uv.lock`).
4. Implement `settings.py` (`pydantic-settings`), `core/redaction.py` (`structlog` JSON processor redacting `gsk_…`, `AIza…`, `sk-or-…`, and `X-RivalDiff-BYOK-Key` headers), `api/routes_health.py` (`GET /healthz` returning `200` with zero external calls), and `main.py` (CORS allowlist + health router).
5. Scaffold `frontend/` with React 18, Vite 5, TypeScript, Tailwind CSS 3, Radix UI primitives, TanStack Query, `zod`, `vitest`, and `App.tsx` route stubs (`/`, `/run/:id`, `/run/:id/no-change`, `/run/:id/gate`, `/run/:id/outputs`, `/run/:id/audit`), then generate `package-lock.json`.
6. Write `Makefile` targets (`dev`, `test`, `lint`, `golden`, `diagram`, `replay-record`, `measure`) and `.github/workflows/ci.yml` (`ruff`, `mypy`, `pytest`, `vitest`, `vite build`, `gitleaks`, `pip-audit`, `npm audit --audit-level=high`).
7. Add `backend/tests/unit/test_redaction.py` verifying synthetic API key patterns (`gsk_test123`, `AIzaSyTest123`, `sk-or-v1-test123`) never survive log serialization.

### Phase Invariants & Pitfalls
- Use raw `httpx` REST for LLM access; keep paid vendor SDKs (`openai`, `anthropic`) out of `pyproject.toml`.
- Keep `.env.example` strictly empty on every value line.

### Human-Only Actions
- Create the public GitHub repository with `main` branch protection.
- Create free Groq and Google AI Studio accounts (dev keys per member + one prod pair), and record current RPM/TPM/RPD limits and provider data-use terms with the verification date.
- Confirm all 2–4 team members are 18+ higher-education students; search fictional names (`Tallyflow`, `Checkwise`, `Cadenza HQ`, `Pulsegrid`) and rename any colliding real-world product.
- Begin recruiting 5 external benchmark participants (`P1–P3` + 2 backups).

### Exit Gate
- `make lint` (`ruff check`, `ruff format --check`, `eslint`) exits `0`.
- `pytest backend/tests/unit/test_redaction.py` passes.
- `cd frontend && npm run build` exits `0`.
- `gitleaks detect --redact` reports `0` findings.
- `GET /healthz` returns HTTP `200`.

---

## Phase 1 — Synthetic Demo Scenarios & Deterministic Diff Engine (Stages 1b & 2, 0 Tokens)

- **Tier & Schedule:** `P0` · Days 1–2 (Wed Dec 9 – Thu Dec 10) · Depends on: Phase 0
- **Goal:** Build the 3 synthetic HTML scenario fixtures and the 100% deterministic, zero-token extraction, noise-filtering, alignment, materiality, and short-circuit engine, frozen by golden tests.

### Blueprint Pointers
Read `blueprint.md` sections `§4.1`–`§4.8` and `§7.2`–`§7.6`.

### Files to Create / Modify
- Demo fixtures: `demo/scenarios/_shared/{feature_table.html, faq.html}`, `demo/scenarios/s1_pricing_overhaul/{scenario.json, t_minus_1.html, t0.html, expected_diff.json, expected_signals.json}`, `demo/scenarios/s2_enterprise_pivot/{scenario.json, home_t_minus_1.html, home_t0.html, pricing_t_minus_1.html, pricing_t0.html, expected_diff.json, expected_signals.json}`, `demo/scenarios/s3_noise_only/{scenario.json, t_minus_1.html, t0.html, expected_diff.json}`
- Backend: `backend/app/config/{noise_rules.yaml, lexicon.yaml}`, `backend/app/ingest/{__init__.py, extractor.py, demo_loader.py}`, `backend/app/diff/{__init__.py, normalize.py, noise.py, align.py, materiality.py, engine.py}`
- Tests: `backend/tests/unit/{test_normalize.py, test_noise.py, test_extractor.py, test_materiality.py}`, `backend/tests/golden/test_golden_diff.py`

### Subagent Delegation
- `Neon (Medium)` [parallel]: S1–S3 HTML fixtures, `_shared/{feature_table.html, faq.html}`, `scenario.json`, `expected_signals.json`, `noise_rules.yaml`, and `lexicon.yaml`.
- `Neon (High)` [parallel]: `extractor.py`, `demo_loader.py`, `normalize.py`, `noise.py`, and their unit tests (`test_normalize.py`, `test_noise.py`, `test_extractor.py`).
- `Carbon (High)` [sequential]: `align.py`, `materiality.py`, `engine.py`, `test_materiality.py`, `test_golden_diff.py` (Hypothesis + determinism), and freezing `expected_diff.json`.

### Build Steps
1. Author full 40–120 KB realistic HTML documents for S1 (`checkwise.example/pricing`), S2 (`cadenzahq.example/` + `/pricing`), and S3 (`pulsegrid.example/`) using the shared 25-row feature table, 8-question FAQ, mega-menu, cookie banner, 3 `<script>` tags, JSON-LD block, hidden CSRF input, 20+ footer links, and Tallyflow positioning (`§7.2`–`§7.6`). Write `scenario.json` + soft `expected_signals.json`.
2. Implement `extractor.py` (`§4.1`): apply E1–E5 boilerplate removal in order (including E4 testimonial/author removal using stdlib `re` pattern `^[—–-]\s?[A-ZÀ-ÖØ-Þ]`), classify `Block.kind`, strip query/fragment from CTA `href_path`, and set `low_content=True` if `<300` chars or `<8` blocks.
3. Implement `normalize.py` (`§4.2`: NFKC, zero-width removal, nbsp, smart quotes, dashes, whitespace collapse) and `noise.py` (`§4.3`: rules N01–N09 loaded from `noise_rules.yaml`, drop keys `<3` chars or pure punctuation, collapse duplicate keys within the same page/section, track Noise Report counts).
4. Implement `align.py` (`§4.4`: `difflib.SequenceMatcher(..., autojunk=False)`, greedy same-kind `rapidfuzz.fuzz.ratio >= 50` replacement pairing with tie-break `(-sim, l.block_id, r.block_id)`, `drop_moves` emitting `N10` reorder counts).
5. Implement `materiality.py` (`§4.5`: normalized number multiset extraction where `3,000 == 3.000 == 3 000 == 3000`, EN/FR commercial lexicon from `lexicon.yaml`, `score = min(2.0, w * m + 0.6 * Δnum + 0.4 * Δkw)`, material iff `score >= 0.45` and not `(m < 0.08 and Δnum == 0 and Δkw == 0)`).
6. Implement `engine.py` (`§4.6`–`§4.7`: `DiffChunk[]`, `DiffResult`, `short_circuit = (len(material_chunk_ids) == 0)`) and `demo_loader.py`.
7. Run the diff engine on S1, S2, and S3, review output against the must-detect/must-suppress checklists (`§7.4`–`§7.6`), and freeze `expected_diff.json` for all 3 scenarios.

### Phase Invariants & Pitfalls
- Import zero LLM modules anywhere inside `backend/app/diff/`.
- Use Python stdlib `re` syntax only (no PCRE `\p{Lu}`).
- Keep `autojunk=False` in `SequenceMatcher` so block alignment never drops frequent tokens.
- Verify every worked-example assertion in `§4.5` inside `test_materiality.py`.

### Exit Gate
- `mypy --strict backend/app/diff` exits `0`.
- `pytest backend/tests/unit backend/tests/golden` passes: `test_normalize_idempotent` (Hypothesis), `test_masks_*`, `test_numbers_equivalence`, `test_golden_s1`, `test_golden_s2`, `test_golden_s3`, `test_s3_short_circuit` (`short_circuit=True`, zero router calls), and `test_determinism` (20 consecutive S1 runs yield identical SHA-256).

---

## Phase 2 — Free-Tier LLM Registry, Resilient Router, Schemas & Guardrails

- **Tier & Schedule:** `P0` · Days 1–4 (Wed Dec 9 – Sat Dec 12) · Depends on: Phase 0, Phase 1 (`DiffChunk` contract)
- **Goal:** Implement the policy-enforced free-tier provider chain, retry/circuit-breaker/fallback router, Pydantic schemas for Calls 1 & 2, deterministic citation verifier, synthesis validators, 0-token template fallback, and token telemetry math.

### Blueprint Pointers
Read `blueprint.md` sections `§5.1`–`§5.15`, `§6.3`, `§8.1`–`§8.3`, and `§8.6`.

### Files to Create / Modify
- Config: `backend/app/config/llm_providers.yaml`
- LLM layer: `backend/app/llm/{__init__.py, registry.py, breaker.py, router.py, chaos.py, schemas.py, verifier.py, synthesis_validators.py, template_synth.py}`, `backend/app/llm/providers/{__init__.py, openai_compat.py, gemini.py, replay.py}`
- Prompts & templates: `backend/app/llm/prompts/{classify_v1.system.md, classify_v1.user.j2, synthesize_v1.system.md, synthesize_v1.user.j2}`, `backend/app/llm/prompts/templates/{ignore.j2, match.j2, counter_position.j2, double_down.j2, copy_ignore.j2, copy_match.j2, copy_counter_position.j2, copy_double_down.j2}`
- Telemetry: `backend/app/core/telemetry.py`
- Tests: `backend/tests/unit/{test_free_only_policy.py, test_verifier.py, test_synthesis_validators.py, test_schema_sketch_drift.py, test_telemetry.py}`, `backend/tests/integration/{test_router_chaos.py, test_injection_fixture.py}`

### Subagent Delegation
- `Neon (Medium)` [parallel]: `llm_providers.yaml`, `prompts/*`, and `templates/*.j2`.
- `Neon (High)` [parallel]: `providers/*`, `schemas.py`, `template_synth.py`, `telemetry.py`, `test_schema_sketch_drift.py`, and `test_telemetry.py`.
- `Carbon (High)` [parallel/integration]: `registry.py`, `breaker.py`, `router.py`, `chaos.py`, `verifier.py`, `synthesis_validators.py`, `test_free_only_policy.py`, `test_verifier.py`, `test_synthesis_validators.py`, `test_router_chaos.py`, and `test_injection_fixture.py`.

### Build Steps
1. Create `llm_providers.yaml` (`§5.1`) with Day-0 verified rate-limit metadata and implement `registry.py` (`enforce_free_policy()` verifying `tier in {free, open_weight_local}`, `price_per_mtok_eur == 0`, denied hosts, and `:free` OpenRouter suffix). Call `enforce_free_policy()` during FastAPI startup in `main.py`.
2. Build raw `httpx` adapters: `openai_compat.py` (Groq, OpenRouter, Ollama) and `gemini.py` (Google AI Studio REST), extracting provider usage tokens (`prompt_tokens`, `completion_tokens`, reasoning/thoughts tokens) and falling back to `tiktoken` (`o200k_base`, `tokens_source="estimated"`). Build `replay.py` to load `replay_call1.json` (`tokens_source="recorded"`).
3. Implement `breaker.py` (open for `retry_after` or 60 s on 429; 30 s on 5xx/timeout), `chaos.py` (demo-only simulated Groq 429 tagged `chaos_injected=True`), and `router.py` (`§5.3`: 60 s deadline, max 8 attempts, pre-emptive token check, 429 retry if `retry_after <= 2` else open breaker & next provider, 1 timeout/5xx retry with backoff + jitter, immediate break on 401/403, `extract_json_object` stripping `<think>…</think>` & Markdown fences, 1 repair re-prompt on JSON/Pydantic failure, BYOK request-scoped chain promotion, `terminal_fallback` handling).
4. Define all schemas in `schemas.py` (`ClassificationOutput`, `SignalLLM`, `CounterInterpretation`, `SynthesisOutput`, `BattlecardEntryLLM`, `CopySuggestionLLM`, `Stance`, `Verdict`, `SignalDecisionIn` from `§5.5`, `§5.9`, `§6.3`).
5. Author `classify_v1` and `synthesize_v1` system/user prompts (`§5.8`, `§5.10`) with XML escaping (`<`, `>`, `&`) on third-party text and frugal `schema_sketch` injection. Add `test_schema_sketch_drift.py` asserting sketch field names match the Pydantic models.
6. Implement `verifier.py` (`§5.6`–`§5.7`): reject unknown `chunk_ids`, deduplicate chunks across signals, track `uncovered_chunk_ids`, verify `before_quote`/`after_quote` (`verified_exact | verified_normalized | empty_ok | unverified` — never fuzzy), overwrite `source_url` & `section_label` from the cited chunk (logging `provenance_corrected`), and compute deterministic `evidence_strength` `E` plus overconfidence warning (`confidence_score - E > 0.35`).
7. Implement `synthesis_validators.py` (`§5.11`: coverage, stance fidelity, unsupported numbers, comparative claim, superlatives, copy cap ≤ 2/signal) and `template_synth.py` (`§5.12`: 0-token Jinja2 templates labelled `generator="template_fallback"`).
8. Implement `telemetry.py` (`§8.1`–`§8.3`, `§5.4`: `N_clean`, `N_raw`, `D`, `saved_clean`, `saved_raw`, 5,000-token Call 1 chunk packing sorted by score desc / max 24 chunks, 4,000-token Call 2 cap / max 6 signals).

### Phase Invariants & Pitfalls
- The LLM never supplies `source_url` or `section_label` to downstream state; always overwrite from `DiffChunk`.
- Never use fuzzy similarity to accept a paraphrased quote; anything outside exact or normalized substring match is `unverified`.
- Record token usage on every completed HTTP attempt, including attempts whose JSON fails Pydantic validation.

### Exit Gate
- `mypy --strict backend/app/llm backend/app/core` exits `0`.
- `pytest` passes `test_free_only_policy.py`, `test_schema_sketch_drift.py`, `test_verifier.py`, `test_synthesis_validators.py`, `test_telemetry.py`, `test_injection_fixture.py`, and all 9 scenarios in `test_router_chaos.py` (`§5.15`).

---

## Phase 3 — Backend State Machine, SQLite Persistence, Hard-Pause Gate API & Audit Chain (Milestone M1 Backend)

- **Tier & Schedule:** `P0` · Days 3–4 (Fri Dec 11 – Sat Dec 12) · Depends on: Phases 1–2
- **Goal:** Wire the 5-stage orchestrator, SQLite persistence, server-enforced Strategic Stance Gate state machine, rate limits, and tamper-evident SHA-256 audit log exports.

### Blueprint Pointers
Read `blueprint.md` sections `§2.2`–`§2.4`, `§3.5`–`§3.6`, `§5.4`, `§6.3`, and `§6.6`–`§6.8`.

### Files to Create / Modify
- Persistence: `backend/app/db/{__init__.py, models.py, repo.py}`
- Core: `backend/app/core/{state_machine.py, orchestrator.py, audit.py, ratelimit.py}`
- API & Exports: `backend/app/api/{routes_demo.py, routes_runs.py, routes_gate.py, routes_synthesis.py, routes_health.py}`, `backend/app/export/{audit_md.j2, battlecard_md.j2}`, `scripts/verify_audit.py`
- Integration tests: `backend/tests/integration/{test_gate_enforcement.py, test_s3_short_circuit_e2e.py, test_audit_chain.py, test_full_demo_run.py}`

### Subagent Delegation
- `Neon (Medium)` [parallel]: `export/{audit_md.j2, battlecard_md.j2}`, `routes_demo.py`, and `/readyz` in `routes_health.py`.
- `Neon (High)` [parallel]: `db/{models.py, repo.py}`, `ratelimit.py`, `routes_runs.py`, `routes_synthesis.py`, and `scripts/verify_audit.py`.
- `Carbon (High)` [core/integration]: `state_machine.py`, `orchestrator.py`, `audit.py`, `routes_gate.py`, and integration tests (`test_gate_enforcement.py`, `test_s3_short_circuit_e2e.py`, `test_audit_chain.py`, `test_full_demo_run.py`).

### Build Steps
1. Implement all 9 SQLModel tables (`runs`, `snapshots`, `baselines`, `diff_chunks`, `signals`, `decisions`, `drafts`, `llm_calls`, `audit_events`) in `models.py` and CRUD/TTL purge helpers in `repo.py` (purge `expires_at < now()` at startup and hourly).
2. Implement `state_machine.py` (`§2.3`) with an explicit allowed-transition dictionary; raise `IllegalTransition` → HTTP `409 {"error":"illegal_transition","state":"…","allowed":[…]}` on any disallowed transition.
3. Implement `audit.py` (`§6.7`–`§6.8`): append-only `AuditEvent` chain (`hash_n = sha256(prev_hash_{n-1} + canonical_json(event_n without hash))`, `prev_hash_0 = "0"*64`), `AuditLog` v1.0 JSON builder, `cognitive_metrics` aggregator, `audit_md.j2` / `battlecard_md.j2` renderers, and CLI `scripts/verify_audit.py`.
4. Implement `orchestrator.py`: background execution of Stages 1–2 → short-circuit (`NO_MATERIAL_CHANGE` without instantiating the router) or Stage 3 (`CLASSIFYING` → `AWAITING_HUMAN_REVIEW` or `LLM_UNAVAILABLE`); Stage 5 synthesis (`SYNTHESIZING` → `AWAITING_DRAFT_REVIEW` or `COMPLETED_NO_ACTION`) reading approved threats strictly from SQLite, attaching deterministic `verified_citation`, `founder_rationale` ("Because you decided: …"), `DRAFT` label, and `review_status="pending"`.
5. Implement `ratelimit.py` (`slowapi` `LIVE_RUNS_PER_IP_PER_HOUR=6`, `SHARED_QUOTA_SAFETY_RATIO` guard) and all routes (`§3.6`):
   - `GET /readyz` (configured providers, open-circuit status, remaining shared-quota estimate — zero keys)
   - `GET /api/demo/scenarios`, `POST /api/runs`, `GET /api/runs/{id}`, `DELETE /api/runs/{id}`
   - `PUT /api/runs/{id}/signals/{sid}/gut` (`409` if decision already exists)
   - `PUT /api/runs/{id}/signals/{sid}/decision` (`SignalDecisionIn`, `fuzz.partial_ratio < 85` anti-copy check, `manually_verified_quote` check for unverified Material Threat, plus promotion of uncovered/overflow chunks logged as `founder_created`)
   - `POST /api/runs/{id}/decisions/submit`, `POST /api/runs/{id}/synthesize`, `PUT /api/runs/{id}/drafts/{did}` (auto-transitions to `COMPLETED` when 0 drafts remain `pending`), `POST /api/runs/{id}/retry-classification`, and `GET /api/runs/{id}/{audit.json, audit.md, battlecard.md}`
6. Strip `X-RivalDiff-BYOK-Key` from `request.scope` prior to logging middleware.

### Phase Invariants & Pitfalls
- Route every `runs.state` mutation exclusively through `state_machine.transition()`.
- `POST /synthesize` must ignore any client-supplied signal list or stance and query SQLite directly.
- Signals marked `ignore_noise` or `needs_more_evidence` must never enter Call 2 prompts.

### Exit Gate
- `pytest backend/tests/integration` passes:
  - `test_gate_enforcement.py`: HTTP `409` on `/synthesize` from every state except `DECISIONS_SUBMITTED`; HTTP `422` on generic/short/copied rationale; HTTP `409` on `/gut` after decision; `respx`-captured Call 2 prompt contains zero dismissed/needs-evidence signal IDs.
  - `test_s3_short_circuit_e2e.py`: S3 reaches `NO_MATERIAL_CHANGE` with 0 LLM calls.
  - `test_full_demo_run.py` + `test_audit_chain.py`: S1/S2 complete end-to-end with `ReplayProvider`, and `python3 scripts/verify_audit.py` exits `0` on the exported JSON.

---

## Phase 4 — Frontend Core Experience: Setup, Progress, Strategic Stance Gate, Outputs & Audit (Milestone M1/M2 Frontend)

- **Tier & Schedule:** `P0` · Days 1–5 (Wed Dec 9 – Sun Dec 13) · Depends on: Phase 3 API contract (build UI early against mocks)
- **Goal:** Deliver a polished, founder-ready 4-screen React SPA with the blind-first Strategic Stance Gate, persistent Frugality Meter, memory-only BYOK modal, draft review workflow, and audit log viewer.

### Blueprint Pointers
Read `blueprint.md` sections `§6.1`–`§6.5`, `§7.1`, `§7.7`, and `§8.4`.

### Files to Create / Modify
- Lib & content: `frontend/src/lib/{api.ts, schemas.ts, byok.ts, format.ts}`, `frontend/src/content/stances.ts`
- Components: `frontend/src/components/{FrugalityMeter.tsx, Stepper.tsx, DiffView.tsx, SignalCard.tsx, CounterInterpretation.tsx, StanceSelector.tsx, RationaleInput.tsx, EvidenceBadge.tsx, ProviderBadge.tsx, ByokModal.tsx, ReplayBanner.tsx, ColdStartBanner.tsx, DraftCard.tsx}`
- Pages & tests: `frontend/src/pages/{Setup.tsx, Progress.tsx, NoChange.tsx, Gate.tsx, Outputs.tsx, Audit.tsx}`, `frontend/src/tests/{gate.test.tsx, byok.test.tsx}`

### Subagent Delegation
- `Neon (Medium)` [parallel]: `content/stances.ts`, `lib/format.ts`, `Stepper.tsx`, `EvidenceBadge.tsx`, `ProviderBadge.tsx`, `ReplayBanner.tsx`, and `ColdStartBanner.tsx`.
- `Neon (High)` [parallel]: `lib/{api.ts, schemas.ts, byok.ts}`, `FrugalityMeter.tsx`, `ByokModal.tsx`, `Setup.tsx`, `Progress.tsx`, `NoChange.tsx`, `Outputs.tsx`, `DraftCard.tsx`, `Audit.tsx`, and `byok.test.tsx`.
- `Carbon (High)` [core UX]: `Gate.tsx`, `DiffView.tsx`, `SignalCard.tsx`, `CounterInterpretation.tsx`, `StanceSelector.tsx`, `RationaleInput.tsx`, blind-first/keyboard/mobile layout rules, and `gate.test.tsx`.

### Build Steps
1. Build `api.ts`, `schemas.ts` (`zod` mirror of backend DTOs), `byok.ts` (React context in memory only — never `localStorage`, `sessionStorage`, or cookies), and deterministic stance trade-off cards in `content/stances.ts` (`§6.5`).
2. Build persistent widgets: `FrugalityMeter.tsx` (`§8.4` collapsed top-right pill + expandable breakdown updated via 1 s polling), `Stepper.tsx`, `ColdStartBanner.tsx` (probes `/healthz` on load and surfaces instant Replay), `ReplayBanner.tsx` (amber), and `ByokModal.tsx` (`type="password" autocomplete="off"`, free-key links, memory-only notice).
3. Build `Setup.tsx` (`/`): 1-click S1/S2/S3 demo buttons (prefilling Tallyflow), demo-only `"Simulate Groq rate limit (429)"` toggle, custom founder positioning & 1–3 public URLs form with baseline selector (`stored`/`wayback`/`pasted`), and public-B2B/GDPR notice.
4. Build `Progress.tsx` (`/run/:id`, 1 s TanStack Query polling showing deterministic counts at 0 tokens) and `NoChange.tsx` (`/run/:id/no-change`: `"No material change detected — 0 LLM tokens spent."`, Noise Report, expandable minor edits, audit export).
5. Build `Gate.tsx` (`/run/:id/gate`, `§6.2`–`§6.4`):
   - Sidebar showing signals + `"Not analyzed by AI"` uncovered/overflow chunks (promotable to manual signals) and `LLM_UNAVAILABLE` manual-review support.
   - **Step A:** blind-first verbatim diff + gut verdict (`1`/`2`/`3` keyboard shortcuts, plus logged `"Skip blind step"`).
   - **Step B:** revealed equal-width side-by-side AI claim and amber `CounterInterpretation` card (`Why you might ignore this` + `Confirm by: …`, stacked **first** on `<768px`), quote verification badges, self-reported model confidence next to deterministic evidence strength, and overconfidence warning.
   - **Step C:** Radix radios for Verdict and Stance + trade-off card, required 20–280 char rationale with free-tier privacy notice, optional AI-label override, unverified-quote confirmation checkbox gating Material Threat, `Ctrl+Enter` save, and Submit confirmation modal showing verdict counts & gut-vs-final changes.
6. Build `Outputs.tsx` (`/run/:id/outputs`: `"Because you decided: '<rationale>'"` chip, verified quotes, talk track, objection/response, stance risk, inline flags, diagonal `DRAFT` watermark until Accept/Edit/Reject, deterministic Needs More Evidence checklist) and `Audit.tsx` (`/run/:id/audit`: timeline, hash-chain badge, MD/JSON/battlecard downloads, Delete Run).

### Phase Invariants & Pitfalls
- Escape all text via React; never use `dangerouslySetInnerHTML`.
- Maintain WCAG AA contrast and Radix keyboard navigation; never add a bulk "Approve All" button.
- Ensure `<768px` mobile layout renders Counter-Interpretation above the AI claim card.

### Exit Gate
- `cd frontend && npm run lint && npm run test && npm run build` exits `0`.
- `gate.test.tsx` validates blind-first reveal, rationale length/generic rules, and unverified-quote gating; `byok.test.tsx` verifies zero writes to `localStorage`/`sessionStorage`/`document.cookie`.
- Full S1, S2, and S3 walkthroughs succeed against the local FastAPI backend.

---

## Phase 5 — Packaging, Free-Tier Deployment, E2E Smoke & Frozen Replays (Milestone M2)

- **Tier & Schedule:** `P0` · Days 5–6 (Sun Dec 13 – Mon Dec 14) · Depends on: Phases 3–4
- **Goal:** Containerize the stack, deploy €0.00 hosting (Vercel Hobby + Render Frankfurt free tier), lock Replay prompt hashes in CI, pass Playwright E2E, and publish the judge quickstart.

### Blueprint Pointers
Read `blueprint.md` sections `§3.2`, `§3.7`, `§7.1`, `§7.8`, and `§11.1`.

### Files to Create / Modify
- Infra & deploy: `backend/Dockerfile`, `docker-compose.yml`, `render.yaml`, `vercel.json`
- Scripts & tests: `scripts/{record_replay.py, naive_token_baseline.py, export_diagram.sh}`, `backend/tests/unit/test_replay_prompt_hash.py`, `e2e/smoke.spec.ts`, `.github/workflows/e2e.yml`
- Docs: `README.md`, `docs/judge-quickstart.md`

### Subagent Delegation
- `Neon (Medium)` [parallel]: `docs/judge-quickstart.md`, `README.md`, and `scripts/export_diagram.sh`.
- `Neon (High)` [parallel]: `backend/Dockerfile`, `docker-compose.yml`, `render.yaml`, `vercel.json`, `scripts/{record_replay.py, naive_token_baseline.py}`, `test_replay_prompt_hash.py`, and Playwright `e2e/smoke.spec.ts` + `.github/workflows/e2e.yml`.

### Build Steps
1. Author `backend/Dockerfile` (Python 3.12 slim, non-root user), `docker-compose.yml` (`api` + `web`), `render.yaml` (`region: frankfurt`, `plan: free`), and `vercel.json` (SPA rewrites + `CSP`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`).
2. Implement `scripts/record_replay.py`, `scripts/naive_token_baseline.py`, and `test_replay_prompt_hash.py` (CI fails if `prompt_sha256` inside `replay_call1.json` drifts from `classify_v1`).
3. Implement `e2e/smoke.spec.ts` and `.github/workflows/e2e.yml`: run `docker compose` on `main`, complete S1 in replay mode, assert API HTTP `409` on premature `/synthesize`, finish the gate and draft review, download `audit.json`, and validate it via `scripts/verify_audit.py`.
4. Author `docs/judge-quickstart.md` (`§7.1` 60-second guide) and `README.md` (3 test paths, installation, Crawling Policy inviting `RivalDiffBot` opt-out, MIT licence, Team + 18+ confirmation, doc links).

### Human-Only Actions
- Link the GitHub repo to Render (Frankfurt, free) and Vercel Hobby; configure production environment variables (`GROQ_API_KEY`, `GEMINI_API_KEY`, `CORS_ALLOWED_ORIGINS`, `ENABLE_CHAOS=true`, `GIT_SHA`) via platform dashboards only.
- Run `python3 scripts/record_replay.py --scenario s1` and `--scenario s2` using a live free key and commit `replay_call1.json` for S1 & S2.

### Exit Gate
- `docker compose up --build` starts cleanly with no manual steps.
- Playwright E2E (`e2e/smoke.spec.ts`) passes against `docker compose`.
- Production `/healthz` and `/readyz` return `200`, and S1, S2, and S3 complete end-to-end on the deployed Vercel URL.

---

## Phase 6 — Live URL Ingestion, SSRF/GDPR Defenses, `robots.txt` & Prompt Freeze (Milestone M3 — P0 Complete)

- **Tier & Schedule:** `P0` · Days 6–7 (Mon Dec 14 – Tue Dec 15) · Depends on: Phase 5
- **Goal:** Complete live public URL fetching with full SSRF, RFC 9309 `robots.txt`, bot-wall, and PII safeguards, wire stored/pasted baselines, and freeze prompts (`v0.9`) ahead of the benchmark.

### Blueprint Pointers
Read `blueprint.md` sections `§4.1`, `§5.13`–`§5.14`, `§10.1`–`§10.7`, and `§12.3` (Days 6–7).

### Files to Create / Modify
- Backend: `backend/app/config/denylist.yaml`, `backend/app/ingest/{url_guard.py, robots.py, fetcher.py, pii.py}`, updates to `backend/app/core/orchestrator.py` and `backend/app/api/routes_runs.py`
- Frontend updates: `Setup.tsx`, `Progress.tsx`, `Gate.tsx` (paste mode UI up to 200 KB, SPA low-content fallback, `>40` chunks redesign banner, promo chip, `<html lang>` warning chip)
- Tests: `backend/tests/unit/{test_url_guard_ssrf.py, test_robots_policy.py, test_pii_redaction.py, test_bot_wall.py}`

### Subagent Delegation
- `Neon (Medium)` [parallel]: `denylist.yaml` and frontend paste/redesign/promo/language-chip states in `Setup.tsx`/`Progress.tsx`/`Gate.tsx`.
- `Neon (High)` [parallel]: `robots.py`, `pii.py`, `test_robots_policy.py`, `test_pii_redaction.py`, and `orchestrator.py` / `routes_runs.py` live/baseline/paste wiring.
- `Carbon (High)` [security-critical]: `url_guard.py` (DNS + redirect-hop SSRF), `fetcher.py` (bot-wall stop, zero-cookie), `test_url_guard_ssrf.py`, and `test_bot_wall.py`.

### Build Steps
1. Implement `denylist.yaml` and `url_guard.py` (`§10.2`, `§10.7`): allow `http`/`https` ports `80`/`443` only, reject `user@host`, resolve DNS and block loopback/private/link-local/CGNAT (`100.64.0.0/10`)/multicast/metadata (`169.254.169.254`) before initial request and after every redirect (max 3 hops), and enforce domain/path denylists.
2. Implement `robots.py` (`§10.3`): identify as `RivalDiffBot/1.0 (+https://github.com/<org>/rivaldiff#crawling-policy)`, cache per run, parse with `urllib.robotparser`, allow on 4xx, disallow on 5xx or network error (RFC 9309).
3. Implement `fetcher.py`: `httpx.AsyncClient` (`connect=5s`, `read=10s`, max 2 MB, `text/html` or `text/plain` only, zero `Cookie` headers/jar, 1 GET per URL per run, `>=1s` per-host spacing), and stop immediately without retrying on bot-wall markers (`cf-chl`, `captcha`, `Just a moment`), offering paste mode.
4. Implement `pii.py`: redact emails (`[REDACTED_EMAIL]`), phone numbers (`[REDACTED_PHONE]`), and `@handles` (`[REDACTED_HANDLE]`) before DB storage and LLM prompts; append `pii_redacted` audit events (counts only).
5. Wire live mode into `orchestrator.py` and frontend: first-run `BASELINE_SAVED` storage in `baselines`, subsequent T-1 vs T0 diffing, `baseline_source="pasted"` (200 KB max), SPA `low_content` redirect, `>40` chunks redesign banner, promo keyword chip, and language heuristic chip.
6. Freeze prompts (`classify_v1`, `synthesize_v1`) and re-record `replay_call1.json` for S1 & S2 if prompts changed.

### Phase Invariants & Pitfalls
- Never execute headless JavaScript against third-party URLs and never rotate user agents or bypass CAPTCHAs/bot walls.
- Validate SSRF IP blocks on every redirect hop (`follow_redirects=False` manual loop).
- Never persist raw unscrubbed text before `pii.py` runs.

### Exit Gate
- `pytest` passes `test_url_guard_ssrf.py`, `test_robots_policy.py`, `test_pii_redaction.py`, `test_bot_wall.py`, `test_injection_fixture.py`, and `test_replay_prompt_hash.py`.
- `pip-audit`, `npm audit --audit-level=high`, and `gitleaks detect --redact` report `0` blockers.
- Build `v0.9` is deployed on Render + Vercel with all P0 features working end-to-end.

---

## Phase 7 — P1 Stretch Features (Conditional)

- **Tier & Schedule:** `P1` · Day 8 (Wed Dec 16, before 20:00 CET Feature Freeze) · Depends on: Phase 6 AND M2/M3 achieved on schedule
- **Go / No-Go Rule:** If any P0 test, deployment bug, or benchmark blocker remains open, **skip Phase 7 entirely** and move straight to Phase 8.

### Blueprint Pointers
Read `blueprint.md` sections `§3.2`, `§5.1`, `§7.8`, `§10.3`, `§10.5`, `§12.2`, and `§12.4`.

### Files to Create / Modify (Strict Priority Order)
1. `frontend/src/replay/{s1Fixture.ts, templateSynth.ts}` — static client-side S1 replay + TypeScript port of the 4 stance templates when the free backend is asleep/down (`"Offline replay — backend unavailable"` banner).
2. `backend/app/ingest/wayback.py` + `backend/tests/unit/test_wayback.py` — Wayback Machine T-1 baseline (1 availability call + 1 `id_` fetch per URL, cached for the run).
3. `docker-compose.yml` `--profile ollama` (`qwen3:8b`) + OpenRouter `:free` adapter integration verification.
4. Hugging Face Spaces Docker backup deployment configuration & README fallback URL.
5. Double-fetch T0 (60 s apart) unstable-block A/B test flag in live mode.

### Subagent Delegation
- `Neon (Medium)` [parallel]: Hugging Face Spaces Docker backup config / README fallback link and `docker-compose.yml` `--profile ollama` wiring.
- `Neon (High)` [parallel]: `frontend/src/replay/{s1Fixture.ts, templateSynth.ts}`, `wayback.py` + `test_wayback.py`, OpenRouter `:free` check, and double-fetch T0 A/B flag.

### Build Steps
1. Implement items 1–5 strictly in order, stopping immediately if time approaches the Day-8 `20:00 CET` Feature Freeze.
2. Add focused unit/integration tests for each P1 addition.

### Exit Gate
- All new P1 unit tests pass; existing P0 CI and Playwright E2E remain 100% green.

---

## Phase 8 — Telemetry Measurement, Benchmark Tooling & All 9 Devpost Deliverables

- **Tier & Schedule:** `P0` · Days 7–9 (Tue Dec 15 – Thu Dec 17) · Depends on: Phase 6
- **Goal:** Automate token/frugality telemetry generation and benchmark report compilation, export architecture diagrams, and complete all 9 required Devpost deliverables with measured, honest data.

### Blueprint Pointers
Read `blueprint.md` sections `§2.1`, `§6.8`, `§8.5`, `§9.1`–`§9.10`, `§10.8`, and `§11.1`–`§11.5`.

### Files to Create / Modify
- Scripts: `scripts/{measure_runs.py, benchmark_report.py}`
- Benchmark kit: `docs/benchmark/{protocol.md, consent_form.md, task_cards/task.md, task_cards/deliverable_template.md, raw_timings.csv, quality_scores.csv, token_stats.csv}`
- Diagrams & docs: `docs/architecture.{mmd,svg,png}`, `docs/{ai-disclosure.md, ai-disclosure.generated.md, time-saved-report.md, human-judgment.md, responsible-ai.md, devpost-page.md, demo-video-script.md}`, `docs/fr/README.fr.md`

### Subagent Delegation
- `Neon (Medium)` [parallel]: Benchmark templates (`consent_form.md`, `task.md`, `deliverable_template.md`, CSV headers), `architecture.mmd` export, `demo-video-script.md`, and `docs/fr/README.fr.md`.
- `Neon (High)` [parallel]: `scripts/{measure_runs.py, benchmark_report.py}` and core docs (`ai-disclosure.md`, `human-judgment.md`, `responsible-ai.md`, `devpost-page.md`).
- `Carbon (High)` [sequential final review]: Cross-document evidence audit against `blueprint.md §1.4` and `§11.1` (all 9 Devpost deliverables).

### Build Steps
1. Implement `scripts/measure_runs.py` (`make measure`): runs S1, S2, and S3 live 5 times each with chaos off and canonical stances (`§7.4`–`§7.5`), writing `docs/benchmark/token_stats.csv` and `docs/ai-disclosure.generated.md` (median/p90 prompt, completion, reasoning tokens, calls/run, attempts/call, fallback rate, latency, `saved_clean` & `saved_raw`).
2. Implement `scripts/benchmark_report.py`: reads `raw_timings.csv` + `quality_scores.csv` and generates `docs/time-saved-report.md` (`§9.10`) with zero hand-typed numbers (per-scenario & median time savings, split times, quality recall/FP table, Stance Gate thinking time, illustrative weekly extrapolation, and `§9.9` limitations).
3. Author the benchmark materials (`protocol.md`, `consent_form.md`, `task.md`, `deliverable_template.md`, CSV headers) from `§9.2`–`§9.8`.
4. Author `docs/architecture.mmd` (`§2.1`) verified against the live codebase and export `.svg` + `.png` (`-b white --size 2400`) via `scripts/export_diagram.sh`.
5. Complete all remaining deliverables (`§11.1`):
   - `docs/ai-disclosure.md`: runtime models, dated Day-0/Day-8 free-tier limits, generated measured token table, full development-time AI table (including Antigravity Claude & Gemini drafting of `blueprint.md` + `Phase.md`), and third-party OSS/templates.
   - `docs/human-judgment.md`: agent-vs-human responsibility table, closed-loop gate design rationale, and aggregated `cognitive_metrics`.
   - `docs/responsible-ai.md`: data inventory, privacy notice, dated free-tier provider data-use caveats (`§10.4`), 18 failure modes (`§10.5`), bias/cognitive risks (`§10.6`), and verbatim limitations statement (`§10.8`).
   - `docs/devpost-page.md` (`§11.2` 13-part outline), `docs/demo-video-script.md` (`§11.4` 2:50 storyboard), and `docs/fr/README.fr.md` (with an English summary at the top).

### Human-Only Actions
- **Day 6:** Run excluded internal pilot benchmark to refine task wording.
- **Day 7:** Run the 6 timed Latin-square sessions (`P1–P3`) on production `v0.9`, perform blind quality grading, commit real `raw_timings.csv` and `quality_scores.csv`, and delete screen recordings after scoring.
- **Day 8:** Re-verify Groq and Google AI Studio free-tier limits and data terms; execute `make measure` with live free keys.
- **Day 9:** Record the ≤3:00 demo video following `§11.4`–`§11.5` (using an already-revoked dummy key for the BYOK shot), perform a second-member frame-by-frame secret check, upload EN `.srt` captions, and publish on YouTube.

### Exit Gate
- `make measure` and `python3 scripts/benchmark_report.py` execute cleanly and populate real measured tables.
- `docs/architecture.{mmd,svg,png}` exist and match the implemented codebase.
- All 9 deliverables in `§11.1` exist with zero unresolved placeholders and verified links. **Feature Freeze reached: Wed Dec 16, 20:00 CET.**

---

## Phase 9 — Code Freeze, Clean-Room Verification & Final Submission

- **Tier & Schedule:** `P0` · Days 9–10 (Thu Dec 17 – Fri Dec 18) · Depends on: Phase 8
- **Goal:** Freeze code (`v1.0.0-rc` → `v1.0-submission`), verify clean-room reproducibility and production resilience, clear every item in the submission checklist, and submit 5 hours before the hard deadline.

### Blueprint Pointers
Read `blueprint.md` sections `§11.5`–`§11.6` and `§12.5`–`§12.6`.

### Files to Create / Modify
- Tags: `v1.0.0-rc` (Thu Dec 17, 18:00 CET) and `v1.0-submission` (Fri Dec 18, 10:00 CET)
- Final link updates only in `README.md` and `docs/devpost-page.md` (YouTube video URL + deployed URLs)

### Subagent Delegation
- `Neon (Medium)` [parallel]: Final `README.md` / `docs/devpost-page.md` URL updates and `.env.example` zero-value check.
- `Neon (High)` [parallel]: Clean-room `docker compose` check, `gitleaks` full-history scan, and staging fallback / BYOK / chaos verification.
- `Carbon (High)` [sequential sign-off]: Pre-tag release audit against `§11.6`, CI/E2E results, and production `/readyz` `GIT_SHA` match.

### Build Steps
1. **Clean-room local check:** Clone into a fresh directory → `cp .env.example .env` → `docker compose up` → run S1 (Replay + template synth) and S3 (0-token short-circuit).
2. **Staging resilience check:** Unset all provider keys on staging → verify S1 uses `ReplayProvider` + `template_synth` and live mode transitions to `LLM_UNAVAILABLE`; verify BYOK with a fresh free key; verify chaos 429 fallback toggle on production.
3. **Full-history secret audit:** `gitleaks detect --redact` across entire Git history → `0` findings; verify `.env.example` has zero values.
4. **Incognito production check:** Open Vercel URL logged-out → confirm `/readyz` is green with `GIT_SHA == v1.0-submission`, S1/S2/S3 run cleanly, and YouTube demo video plays logged-out under 3:00.

### Human-Only Actions
- Complete every checkbox in `blueprint.md §11.6` on Day 10 (`09:00 CET`).
- Invite and confirm all 2–4 team members on the Devpost submission.
- Submit on Devpost by **Fri Dec 18, 2026, 12:00 CET** (5-hour buffer before the **17:00 CET** hard deadline) and archive a screenshot of the `"Submitted"` confirmation.
- Freeze `main` at `17:00 CET` and keep free-tier keys active and quota-guarded throughout judging.

### Exit Gate
- CI and Playwright E2E green on tag `v1.0-submission`; production `/readyz` matches `v1.0-submission`; `§11.6` checklist 100% checked; Devpost submission confirmed before `17:00 CET`.

---

## Cut & Recovery Playbook (If Behind Schedule)

- **Never cut:** Strategic Stance Gate + HTTP `409` server enforcement, deterministic citation verifier, 0-token short-circuit, free-tier fallback chain, hash-chained audit log, measured Time-Saved benchmark, all 9 Devpost deliverables, and the ≤3:00 demo video.
- **Cut first if M1 (`Sat Dec 12 22:00`), M2 (`Sun Dec 13 22:00`), or M3 (`Tue Dec 15 20:00`) slips:** Drop the entire **Phase 7 (`P1`)** scope (`Wayback`, static offline SPA replay, Ollama compose profile, HF backup, double-fetch A/B check). If M1 slips on Call 2, ship synthesis with `template_synth` temporarily while fixing Call 2. If benchmark recruits no-show, use backups or report actual `n` honestly without substituting team members silently.
