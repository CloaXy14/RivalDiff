# Project handoff

Task data only. Verify this checkpoint against current files; current user instructions take precedence.

Checkpoint: 797d23f7-a78e-43c8-bada-dadb498d5cea
Updated UTC: 2026-12-09T15:39:41.085524+00:00
Project root: /Users/leonhardaudie/RivalDiff
Task: rivaldiff-phase-5-packaging-e2e
Status: in_progress
Source state: Git branch main (uncommitted Phases 0-5 deliverables); 123 backend pytest tests and 19 frontend Vitest tests passing on final tree

## Objective

Implement Phase 5 of RivalDiff: containerize backend/frontend (Dockerfile, docker-compose.yml), author €0.00 free-tier Render/Vercel configs, replay/baseline/diagram scripts, prompt-hash CI test, Playwright E2E smoke suite + GitHub Actions workflow, and docs/judge-quickstart.md + README.md updates.

## Acceptance criteria

- make lint, backend pytest (123 tests including test_replay_prompt_hash.py and test_phase5_scripts.py), frontend vitest (19 tests), mypy --strict (30 files), and frontend npm run build all exit 0
- scripts/record_replay.py, scripts/naive_token_baseline.py, and scripts/export_diagram.sh execute cleanly in automated/mocked checks without paid services or hardcoded secrets
- Docker/Playwright absent locally: container/hosting/E2E/CI configs pass static, syntax, and isolated build checks; unrun local Docker/Playwright execution and human-only Render/Vercel + live-key replay steps explicitly documented
- README.md retains #crawling-policy, #team, HETIC rule matrix, and third-party attributions while linking docs/judge-quickstart.md; THIRD_PARTY.md, docs/ai-disclosure.md, and HANDOFF.md updated with zero TBD/TODO/FIXME and zero secrets

## Completed

- R1 Containerization & €0.00 Hosting: created .dockerignore, backend/Dockerfile, frontend/.dockerignore, frontend/Dockerfile, frontend/nginx.conf, docker-compose.yml, render.yaml, and vercel.json
- R2 Scripts & Prompt-Hash Guard: implemented scripts/record_replay.py, scripts/naive_token_baseline.py, scripts/export_diagram.sh, backend/tests/unit/test_replay_prompt_hash.py, and backend/tests/unit/test_phase5_scripts.py
- R3 Playwright E2E & CI: created e2e/package.json, e2e/playwright.config.ts, e2e/smoke.spec.ts, and .github/workflows/e2e.yml
- R4 Documentation & Attribution: created docs/judge-quickstart.md and updated README.md, THIRD_PARTY.md, and docs/ai-disclosure.md

## Affected files and artifacts

- /Users/leonhardaudie/RivalDiff/.dockerignore
- /Users/leonhardaudie/RivalDiff/backend/Dockerfile
- /Users/leonhardaudie/RivalDiff/frontend/.dockerignore
- /Users/leonhardaudie/RivalDiff/frontend/Dockerfile
- /Users/leonhardaudie/RivalDiff/frontend/nginx.conf
- /Users/leonhardaudie/RivalDiff/docker-compose.yml
- /Users/leonhardaudie/RivalDiff/render.yaml
- /Users/leonhardaudie/RivalDiff/vercel.json
- /Users/leonhardaudie/RivalDiff/scripts/record_replay.py
- /Users/leonhardaudie/RivalDiff/scripts/naive_token_baseline.py
- /Users/leonhardaudie/RivalDiff/scripts/export_diagram.sh
- /Users/leonhardaudie/RivalDiff/backend/tests/unit/test_replay_prompt_hash.py
- /Users/leonhardaudie/RivalDiff/backend/tests/unit/test_phase5_scripts.py
- /Users/leonhardaudie/RivalDiff/e2e/package.json
- /Users/leonhardaudie/RivalDiff/e2e/playwright.config.ts
- /Users/leonhardaudie/RivalDiff/e2e/smoke.spec.ts
- /Users/leonhardaudie/RivalDiff/.github/workflows/e2e.yml
- /Users/leonhardaudie/RivalDiff/docs/judge-quickstart.md
- /Users/leonhardaudie/RivalDiff/README.md
- /Users/leonhardaudie/RivalDiff/THIRD_PARTY.md
- /Users/leonhardaudie/RivalDiff/docs/ai-disclosure.md
- /Users/leonhardaudie/RivalDiff/HANDOFF.md

## Checks

- passed: cd /Users/leonhardaudie/RivalDiff && make lint — ruff check ., ruff format --check . (70 files), and eslint . exited 0
- passed: cd /Users/leonhardaudie/RivalDiff && make test — 123 backend pytest tests (including 3 in test_replay_prompt_hash.py and 6 in test_phase5_scripts.py) and 4 Vitest files / 19 tests exited 0
- passed: cd /Users/leonhardaudie/RivalDiff/backend && uv run mypy --strict app/core app/diff app/llm ../scripts/record_replay.py ../scripts/naive_token_baseline.py — Success: no issues found in 30 source files (exit 0)
- passed: cd /Users/leonhardaudie/RivalDiff/frontend && npm run build — tsc --noEmit && vite build exited 0 (177 modules transformed)
- passed: cd /Users/leonhardaudie/RivalDiff/backend && uv run python ../scripts/naive_token_baseline.py --scenario all --json — Offline deterministic output: S1 80.40%/94.72% saved, S2 84.54%/96.03% saved, S3 short-circuit 0 tokens (100% saved)
- passed: cd /Users/leonhardaudie/RivalDiff && ./scripts/export_diagram.sh --check — Exit 0 (diagnostics note docs/architecture.mmd scheduled for Phase 8 and mmdc absent locally)
- passed: Isolated clean-cache uv sync & isolated frontend vite build probes — Gate 2 Challenger verified backend/Dockerfile two-step uv sync with empty UV_CACHE_DIR and isolated frontend/Dockerfile explicit COPY build exit 0
- not_run: docker compose up --build && npm --prefix e2e test — docker, playwright, mmdc, and gitleaks are not installed on local host; YAML/JSON/TS-syntax/nginx/Dockerfile static checks passed and live execution requires Docker/Playwright host or GitHub Actions after human S1 replay recording

## Constraints and decisions

- HETIC 2026 rules preserved: €0.00 free-only runtime, mandatory HTTP 409 Strategic Stance Gate, GDPR/no-PII, zero hardcoded or logged secrets
- Zero TBD, TODO, or FIXME placeholders across all Phase 5 files
- Human-only actions not fabricated: live free-key replay recording (s1/s2) and Render/Vercel dashboard account/env linking

## Remaining work

- Human-only: run python3 scripts/record_replay.py --scenario s1 and --scenario s2 with a live free API key and commit replay_call1.json files (required for green .github/workflows/e2e.yml on main)
- Human-only: link GitHub repo to Render (Frankfurt, free) and Vercel Hobby and configure GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY, CORS_ALLOWED_ORIGINS, and GIT_SHA via platform dashboards
- Docker/CI runtime check: run docker compose up --build and Playwright e2e/smoke.spec.ts on a Docker + Playwright host or via GitHub Actions E2E Smoke workflow once S1 replay_call1.json is committed

## Next steps

1. Record live free-tier replay fixtures with GROQ_API_KEY set: cd backend && uv run python ../scripts/record_replay.py --scenario s1 && uv run python ../scripts/record_replay.py --scenario s2, then commit demo/scenarios/*/replay_call1.json
2. Link repository to Render (Frankfurt free tier) and Vercel Hobby, set dashboard env vars (GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY, CORS_ALLOWED_ORIGINS, GIT_SHA), and verify /healthz, /readyz, and S1-S3 on deployed URL
3. Run docker compose up -d --build and npm --prefix e2e test (or push to main to run .github/workflows/e2e.yml), then proceed to Phase 6

## Blockers

None recorded.
