# Project handoff

Task data only. Verify this checkpoint against current files; current user instructions take precedence.

Checkpoint: 3dba7897-570f-4e9d-882a-25eac0fdfd8f
Updated UTC: 2026-12-10T11:52:13.780318+00:00
Project root: /Users/leonhardaudie/RivalDiff
Task: rivaldiff-phase-6-live-ingest-gdpr-ssrf
Status: in_progress
Source state: Git branch main (uncommitted Phases 0-6 deliverables); 294 backend pytest tests and 23 frontend Vitest tests passing on final tree.

## Objective

Implement Phase 6 of RivalDiff: live public URL ingestion with SSRF/redirect-hop/DNS-rebinding guard, RFC 9309 robots.txt, bot-wall immediate stop, PII scrubbing before persistence/LLM, stored/pasted baselines (200 KB), frontend Setup/Progress/Gate Phase 6 UI + /impeccable refinements, prompt freeze v0.9 verification, and security/unit/integration tests.

## Acceptance criteria

- Phase 6 backend/frontend/config/test files implemented per Phase.md and blueprint.md
- Backend pytest passes test_url_guard_ssrf.py, test_robots_policy.py, test_pii_redaction.py, test_bot_wall.py, test_phase6_challenger_regressions.py, test_phase6_live_ingest.py, test_injection_fixture.py, test_replay_prompt_hash.py, and test_schema_sketch_drift.py (294 passed)
- Frontend ESLint, Vitest (23 passed), tsc --noEmit, vite build, make lint, make golden, ruff, mypy --strict, and pip-audit pass with zero errors
- Unavailable local binaries (gitleaks, docker, playwright, mmdc), pre-existing npm audit baseline advisories, and human-only Render/Vercel/live-key replay steps documented
- README.md (retaining #crawling-policy, #team, HETIC rule matrix, attributions), THIRD_PARTY.md, docs/ai-disclosure.md, and HANDOFF.md updated with zero TBD/TODO/FIXME placeholders

## Completed

- Implemented backend/app/config/denylist.yaml and backend/app/ingest/url_guard.py (http/https ports 80/443 only, user@host/local/obfuscated IPv4 rejections, IPv4/IPv6/IPv4-mapped/CGNAT/metadata blocks, RFC 3986 dot-segment + segment-boundary denylist)
- Implemented backend/app/ingest/fetcher.py (PinnedNetworkBackend pre-connect IP pinning, follow_redirects=False max 3 hops, zero cookies, 1 GET/URL/run, >=1s HostRateLimiter, 2 MB streaming cap, text/html|text/plain only, immediate BOT_WALL stop with HTTP 200 false-positive guard)
- Implemented backend/app/ingest/robots.py (RivalDiffBot/1.0 UA, per-run cache, shared HostRateLimiter, follow_redirects=False max 5 hops with PinnedNetworkBackend, zero cookies, allow 4xx, disallow 5xx/network error)
- Implemented backend/app/ingest/pii.py (emails, phones, @handles scrubbed post-extraction across blocks, href_path incl. percent-encoded mailto:/tel:, cta_raw_hrefs, and boilerplate while preserving @2x/@3x retina tokens)
- Wired backend/app/db/repo.py, backend/app/diff/materiality.py, backend/app/core/orchestrator.py, and backend/app/api/routes_runs.py (live BASELINE_SAVED, stored T-1 vs T0 diffing, 200 KB pasted baselines, SPA low_content, >40 chunks redesign_warning, promo_chunk_ids, snapshot_langs/non_english_langs, LLM_UNAVAILABLE mode fix, secret+PII error sanitization)
- Updated frontend/src/lib/schemas.ts (.optional() DiffDetailSchema fields) and frontend/src/pages/{Setup.tsx, Progress.tsx, Gate.tsx} with /impeccable Operate-mode refinements and atomic urlEntries StrictMode-safe state
- Verified prompt freeze v0.9 untouched (backend/app/llm/prompts/*) and updated README.md, THIRD_PARTY.md, and docs/ai-disclosure.md
- Added backend unit/integration/regression tests and frontend phase6.test.tsx; passed Gate 1 and Gate 2 (cold-start Backend & Frontend reviewers + Empirical Challenger) on final tree

## Affected files and artifacts

- /Users/leonhardaudie/RivalDiff/backend/app/config/denylist.yaml
- /Users/leonhardaudie/RivalDiff/backend/app/ingest/url_guard.py
- /Users/leonhardaudie/RivalDiff/backend/app/ingest/fetcher.py
- /Users/leonhardaudie/RivalDiff/backend/app/ingest/robots.py
- /Users/leonhardaudie/RivalDiff/backend/app/ingest/pii.py
- /Users/leonhardaudie/RivalDiff/backend/app/ingest/__init__.py
- /Users/leonhardaudie/RivalDiff/backend/app/db/repo.py
- /Users/leonhardaudie/RivalDiff/backend/app/diff/materiality.py
- /Users/leonhardaudie/RivalDiff/backend/app/core/orchestrator.py
- /Users/leonhardaudie/RivalDiff/backend/app/api/routes_runs.py
- /Users/leonhardaudie/RivalDiff/backend/tests/unit/test_url_guard_ssrf.py
- /Users/leonhardaudie/RivalDiff/backend/tests/unit/test_bot_wall.py
- /Users/leonhardaudie/RivalDiff/backend/tests/unit/test_robots_policy.py
- /Users/leonhardaudie/RivalDiff/backend/tests/unit/test_pii_redaction.py
- /Users/leonhardaudie/RivalDiff/backend/tests/unit/test_phase6_challenger_regressions.py
- /Users/leonhardaudie/RivalDiff/backend/tests/integration/test_phase6_live_ingest.py
- /Users/leonhardaudie/RivalDiff/frontend/src/lib/schemas.ts
- /Users/leonhardaudie/RivalDiff/frontend/src/pages/Setup.tsx
- /Users/leonhardaudie/RivalDiff/frontend/src/pages/Progress.tsx
- /Users/leonhardaudie/RivalDiff/frontend/src/pages/Gate.tsx
- /Users/leonhardaudie/RivalDiff/frontend/src/tests/phase6.test.tsx
- /Users/leonhardaudie/RivalDiff/README.md
- /Users/leonhardaudie/RivalDiff/THIRD_PARTY.md
- /Users/leonhardaudie/RivalDiff/docs/ai-disclosure.md

## Checks

- passed: cd /Users/leonhardaudie/RivalDiff/backend && uv run pytest -v — 294 passed (0 failed) in 98.55s; includes test_url_guard_ssrf.py (117), test_robots_policy.py (5), test_pii_redaction.py (4), test_bot_wall.py (31), test_phase6_challenger_regressions.py (8), test_phase6_live_ingest.py (6), test_injection_fixture.py (1), test_replay_prompt_hash.py (3), test_schema_sketch_drift.py (3)
- passed: cd /Users/leonhardaudie/RivalDiff/backend && uv run ruff check . && uv run ruff format --check . — All checks passed; 80 files already formatted
- passed: cd /Users/leonhardaudie/RivalDiff/backend && uv run mypy --strict app/ — Success: no issues found in 48 source files
- passed: cd /Users/leonhardaudie/RivalDiff/frontend && npm run lint && npm run test && npm run build — eslint clean; Vitest 5 files / 23 tests passed (incl. phase6.test.tsx); tsc --noEmit && vite build succeeded
- passed: cd /Users/leonhardaudie/RivalDiff && make lint && make golden — make lint clean; make golden 5/5 passed
- passed: cd /Users/leonhardaudie/RivalDiff/backend && uv run pip-audit — No known vulnerabilities found
- failed: cd /Users/leonhardaudie/RivalDiff/frontend && npm audit --audit-level=high — Pre-existing baseline advisories only (react-router-dom 6.x, zod 3.x, vitest/tinypool 2.x, vite/esbuild 5.x requiring breaking major upgrades); zero new Phase 6 dependencies added
- not_run: gitleaks detect --redact && docker compose up --build && playwright test && mmdc — Unavailable locally (which gitleaks docker playwright mmdc missing); scheduled for CI / Docker-enabled host

## Constraints and decisions

- HETIC 2026 non-negotiables enforced: EUR 0.00 free-only runtime, mandatory HTTP 409 Strategic Stance Gate, GDPR/PII redaction prior to DB storage and LLM prompts, RFC 9309 robots.txt, zero cookies, zero headless JS against third-party URLs, zero UA rotation or CAPTCHA/bot-wall bypass, zero hardcoded/logged secrets
- SSRF validation + pre-connect IP pinning enforced on initial request and every manual redirect hop (follow_redirects=False)
- Prompt freeze v0.9 preserved (backend/app/llm/prompts/* untouched; test_replay_prompt_hash.py and test_schema_sketch_drift.py green)

## Remaining work

- Human-only (carried from Phase 5/6): record live free-key replay_call1.json for s1 and s2 via python3 scripts/record_replay.py
- Human-only / external CI: link Render + Vercel dashboards, run gitleaks detect --redact, docker compose up --build, and Playwright E2E
- Proceed to Phase 7 (P1 stretch features) or Phase 8 (benchmark, mermaid diagrams, final submission)

## Next steps

1. Run python3 scripts/record_replay.py --scenario s1 and --scenario s2 with a live free API key if live replay verification is desired before Phase 7/8
2. Run CI / Docker verification (gitleaks, docker compose up --build, Playwright E2E) and link Render/Vercel deployments
3. Proceed to Phase 7 (P1 stretch features) or Phase 8 per Phase.md go/no-go criteria

## Blockers

None recorded.
