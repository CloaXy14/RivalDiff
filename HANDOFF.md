# Project handoff

Task data only. Verify this checkpoint against current files; current user instructions take precedence.

Checkpoint: review-2026-12-10-post-phase6
Updated UTC: 2026-12-10 (read-only audit, after commit dc7f48c)
Project root: C:\Users\Cornelius Darrel\Documents\RivalDiff (previous checkpoint was written from /Users/leonhardaudie/RivalDiff)
Repo: https://github.com/CloaXy14/RivalDiff (branch main, clean)
Status: Phase 0–6 code committed; CI fixes ready locally (uncommitted); E2E blocked on replay fixture; Phase 7/8/9 not started
Deadline: code freeze Thu Dec 17 18:00 CET · submit Fri Dec 18 12:00 CET (hard 17:00 CET)

Sources reviewed: previous HANDOFF.md, Phase.md, blueprint.md (§10 security, §11 deliverables, §12, Appendix A), GitHub Actions runs for dc7f48c / 805ce42 / 3128672, local gitleaks (Docker) and npm audit.

Legend: `[x]` done and verified · `[~]` done in code but exit gate not met · `[ ]` open · **(H)** human-only action

---

## 1. Failed GitHub checks

Latest pushed run on `dc7f48c` (2026-12-10): Backend green; Frontend, Secret Scan and E2E red.
CI fixes applied locally on 2026-12-11. **Not yet committed or pushed.**

- [x] **gitleaks:** the fake test key at `backend/tests/integration/test_router_chaos.py:368` is marked `# gitleaks:allow`, and its historic fingerprint (commit 3128672) is in `.gitleaksignore`. Local gitleaks v8.21.2: 0 findings on full history and 0 on the working tree.
- [x] **npm audit:** upgraded react-router-dom 6→7.18.7, zod 3→4.6.7, vite 5→7.3.8, vitest 2→4.1.12, @vitejs/plugin-react 4→5.2.0, and regenerated `package-lock.json` (npm 10 crashes on the peer graph, so the lockfile was generated with npm 11; `npm ci` on npm 10 works with it). Removed the v6 `future` router flags (now defaults) and fixed one mock type in `byok.test.tsx`. Result: `npm audit` 0 vulnerabilities; lint, 23/23 tests and build pass.
- [x] **Node 20 deprecation:** actions bumped to checkout@v7, setup-node@v7, setup-python@v7, setup-uv@v10 (all node24); CI Node 20→22; `frontend/Dockerfile` moved to `node:22-alpine` (vite 7 needs ≥20.19/22.12). Docker image builds.
- [x] **mypy scope:** CI now runs `mypy --strict app/` (48 files, clean).
- [ ] **E2E Smoke:** still fails at pre-flight because `demo/scenarios/s1_pricing_overhaul/replay_call1.json` is missing. Blocked on the human replay recording (§3).
- [ ] Follow-up (non-blocking): the vite build warns that the main chunk is >500 kB, and `.passthrough()` is deprecated in zod 4 (`.loose()`).

## 2. Phase status

| Phase | Code | Exit gate | Open items |
|---|---|---|---|
| 0 Bootstrap | [x] | [x] | gitleaks 0 locally; confirm on GitHub after push |
| 1 Diff engine | [x] | [x] | — |
| 2 LLM router | [x] | [x] | — |
| 3 State machine / gate API | [x] | [x] | TTL purge runs at startup only; spec says startup **and hourly** (§4) |
| 4 Frontend | [x] | [~] | Manual S1/S2/S3 walkthrough against the local backend not recorded |
| 5 Packaging / deploy | [x] | [ ] | `docker compose up --build` not verified, Playwright E2E not passing, no prod deploy, no replay fixtures |
| 6 Live ingest / SSRF / PII | [x] | [ ] | Tests pass locally (294 backend / 23 frontend per last checkpoint), npm audit/gitleaks now clean locally; v0.9 not deployed |
| 7 P1 stretch | [ ] | [ ] | Go/no-go rule says skip while any P0 gate is open |
| 8 Telemetry / benchmark / 9 deliverables | [ ] | [ ] | Nothing started (see §5) |
| 9 Freeze / submit | [ ] | [ ] | — |

## 3. Human-only actions (blocking)

- [ ] **(H)** Record `replay_call1.json` for S1 and S2 with a live free key: `python scripts/record_replay.py --scenario s1` (and `s2`), then commit. Unblocks the E2E check and the prompt-hash guard (`test_replay_prompt_hash.py` currently has no fixtures to check).
- [ ] **(H)** Link the repo to Render (Frankfurt, free) and Vercel Hobby. Set `GROQ_API_KEY`, `GEMINI_API_KEY`, `CORS_ALLOWED_ORIGINS`, `ENABLE_CHAOS=true` and `GIT_SHA` in the dashboards only.
- [ ] **(H)** Verify prod `/healthz` and `/readyz` return 200 and that S1/S2/S3 run on the Vercel URL.
- [ ] **(H)** Phase 0 leftovers if not already done: `main` branch protection, a Day-0 record of free-tier limits and data terms (with date), and the fictional-name collision search.
- [ ] **(H)** Recruit benchmark participants (P1–P3 + 2 backups); internal pilot on Day 6.
- [ ] **(H)** Team table in README: real legal names (currently "Member A–D … complete with legal name").

## 4. Security / compliance gaps (blueprint §10.7, §10.2)

- [x] SSRF guard with per-hop re-validation, IP pinning, ports 80/443, CGNAT/metadata blocks (`url_guard.py`, `fetcher.py`)
- [x] RFC 9309 robots.txt, bot-wall stop, zero cookies, 2 MB cap, content-type allowlist
- [x] PII scrubbing before persistence/LLM, plus a `pii_redacted` audit event
- [x] BYOK header stripped from the ASGI scope (`main.py`); structlog redaction
- [x] Vercel CSP, nosniff and no-referrer headers; 200 KB pasted-baseline limit
- [ ] **Crawler UA URL is wrong:** `url_guard.py:20` and README:183 point to `github.com/rivaldiff/rivaldiff#crawling-policy`, but the repo is `CloaXy14/RivalDiff`. Site owners would follow a dead link.
- [ ] **TTL purge only at startup** (`main.py:39`). §3 / §10.2 require an hourly purge as well.
- [ ] **Global request body limit (64 KB, paste 200 KB) not found** in the app. Only the per-field paste limit exists. Confirm, or add a middleware cap (§10.7 Abuse).
- [ ] **Supply chain:** no `.github/dependabot.yml` (§10.7 calls for Dependabot alerts).
- [ ] **PR template** with the AI-disclosure checkbox is missing (`.github/pull_request_template.md`, §11.3).
- [ ] gitleaks at 0 on full history (see §1)
- [ ] Privacy notice linked in the SPA footer → `docs/responsible-ai.md#privacy-notice`. That doc doesn't exist yet.

## 5. Phase 8: deliverables not started (all missing on disk)

- [ ] `scripts/measure_runs.py` (`make measure`) → `docs/benchmark/token_stats.csv` and `docs/ai-disclosure.generated.md`
- [ ] `scripts/benchmark_report.py` → `docs/time-saved-report.md`
- [ ] `docs/benchmark/{protocol.md, consent_form.md, task_cards/task.md, task_cards/deliverable_template.md, raw_timings.csv, quality_scores.csv}`
- [ ] `docs/architecture.{mmd,svg,png}` (Makefile `diagram` target exists; mmdc not installed locally)
- [ ] `docs/human-judgment.md`, `docs/responsible-ai.md` (needs dated provider-terms quotes and the verbatim §10.8 limitations), `docs/devpost-page.md`, `docs/demo-video-script.md`, `docs/fr/README.fr.md`
- [ ] `docs/ai-disclosure.md`: add the measured token table, dated free-tier limits, and every dev-time AI tool used (including this Claude Code session)
- [ ] **(H)** Run the benchmark sessions, blind grading, live `make measure`, record the ≤3:00 video, upload captions

## 6. Phase 7: P1 stretch (only if every P0 gate is green)

- [ ] `frontend/src/replay/{s1Fixture.ts, templateSynth.ts}` offline replay
- [ ] `backend/app/ingest/wayback.py` + test (API currently returns "scheduled for Phase 7")
- [ ] `docker-compose.yml --profile ollama` + OpenRouter `:free` check
- [ ] Hugging Face Spaces backup + README fallback URL (CSP already allows `*.hf.space`)
- [ ] Double-fetch T0 A/B flag

## 7. Phase 9 / §11.6 final checklist

- [ ] All 9 deliverables meet §11.1 "Done when"
- [ ] Tags `v1.0.0-rc` (Dec 17 18:00) and `v1.0-submission` (Dec 18 10:00); prod `/readyz` `GIT_SHA` matches
- [ ] Clean-room clone → `docker compose up` → S1 + S3 work
- [ ] Staging with keys removed → Replay + template synth; live mode → `LLM_UNAVAILABLE`; BYOK and chaos toggle verified
- [ ] **(H)** Devpost fields, gallery, team invites, submit by 12:00 CET, save a screenshot

---

## Suggested order

1. ~~Clear CI~~ done locally; commit + push, then confirm CI/Secret Scan go green on GitHub.
2. Small security fixes: UA URL, hourly purge, body-size cap, Dependabot, PR template.
3. **(H)** Record the replays, deploy to Render + Vercel, then get E2E green → closes Phases 5–6 (M2/M3).
4. Phase 8 scripts and docs (only real data for the benchmark and token numbers).
5. Phase 7 only if time remains before Dec 16 20:00 feature freeze.

## Checks run in this review

- gitleaks v8.21.2 (Docker, read-only mount): 1 finding (`generic-api-key`, test_router_chaos.py:368)
- `npm audit --audit-level=high` (frontend): fails with 1 critical, 3 high and some moderate advisories, as listed above
- GitHub Actions API: CI and E2E conclusions/annotations for the last 3 commits
- Not re-run in this review: pytest, vitest, ruff, mypy, build. The numbers above come from the previous checkpoint (294 backend / 23 frontend passing); the CI Backend job is green on dc7f48c.
