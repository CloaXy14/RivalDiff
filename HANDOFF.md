# Project handoff

Task data only. Verify this checkpoint against current files; current user instructions take precedence.

Checkpoint: e2e-green-github-2026-12-11
Updated UTC: 2026-12-11 (branch docs/responsible-ai, on top of 773e5fd)
Project root: C:\Users\Cornelius Darrel\Documents\RivalDiff (previous checkpoint was written from /Users/leonhardaudie/RivalDiff)
Repo: https://github.com/CloaXy14/RivalDiff (branch main at 5b12859)
Status: All GitHub checks green (main at b5b70de). Render backend live and verified at b5b70de. Open: Vercel frontend (friend's account), Phases 7/8/9
Deadline: code freeze Thu Dec 17 18:00 CET · submit Fri Dec 18 12:00 CET (hard 17:00 CET)

Sources reviewed: previous HANDOFF.md, Phase.md, blueprint.md (§10 security, §11 deliverables, §12, Appendix A), GitHub Actions runs for dc7f48c / 805ce42 / 3128672, local gitleaks (Docker) and npm audit.

Legend: `[x]` done and verified · `[~]` done in code but exit gate not met · `[ ]` open · **(H)** human-only action

---

## 1. Failed GitHub checks

CI fixes merged via PR #1 (9bfbff5) and verified green on GitHub by the user. Note: setup-uv was reverted to v5 in 701eea1.

- [x] **gitleaks:** the fake test key at `backend/tests/integration/test_router_chaos.py:368` is marked `# gitleaks:allow`, and its historic fingerprint (commit 3128672) is in `.gitleaksignore`. Local gitleaks v8.21.2: 0 findings on full history and 0 on the working tree.
- [x] **npm audit:** upgraded react-router-dom 6→7.18.7, zod 3→4.6.7, vite 5→7.3.8, vitest 2→4.1.12, @vitejs/plugin-react 4→5.2.0, and regenerated `package-lock.json` (npm 10 crashes on the peer graph, so the lockfile was generated with npm 11; `npm ci` on npm 10 works with it). Removed the v6 `future` router flags (now defaults) and fixed one mock type in `byok.test.tsx`. Result: `npm audit` 0 vulnerabilities; lint, 23/23 tests and build pass.
- [x] **Node 20 deprecation:** actions bumped to checkout@v7, setup-node@v7, setup-python@v7, setup-uv@v10 (all node24); CI Node 20→22; `frontend/Dockerfile` moved to `node:22-alpine` (vite 7 needs ≥20.19/22.12). Docker image builds.
- [x] **mypy scope:** CI now runs `mypy --strict app/` (48 files, clean).
- [x] **E2E Smoke (local, 2026-12-11):** `npx playwright test` passes against `docker compose`, both with the Gemini key and keyless (the CI condition: empty env file, `/readyz` no providers). Steps taken:
  - Google retired `gemini-2.5-flash` / `gemini-2.5-flash-lite` for new keys (HTTP 404 *"no longer available to new users"*). Replaced in `llm_providers.yaml` with `gemini_31_flash_lite` (`gemini-3.1-flash-lite`) as Gemini fallback #1 and `gemini_35_flash_lite` (`gemini-3.5-flash-lite`) as #2 in both chains. Dropped `thinking_budget: 0`. Updated the 3 integration tests, README, judge quickstart, ai-disclosure and blueprint (§2.1, §5.1, §6.7 example, §11.3). `limits:` values are copied from the old entries and still `checked_at: unverified_default`.
  - Recorded the replays (real calls, `prompt_sha256` guard passes). **S1** with `gemini-3.1-flash-lite`: 3 grounded signals (packaging, AI-reports feature, pricing), matching all 3 expected groups. 3.5-flash-lite gave only 2 signals or broke the schema (>8 chunk_ids). **S2** with `gemini-3.5-flash-lite`: 3 grounded signals (ICP pivot, pricing, security features), meeting `min_groups_matched: 3`. 3.1-flash-lite gave 2 signals or broke the schema (13 chunk_ids). The fixture is a recording that met the scenario's bar; 2 of 9 S1/S2 attempts failed schema validation.
  - Fixed a race in `e2e/smoke.spec.ts`: `locator("article").count()` ran before the draft cards rendered. It now waits for the first card.
  - Backend after the change: 294 passed, ruff and mypy clean; gitleaks on `demo/`: 0.
- [x] **E2E on GitHub:** `E2E Smoke` workflow green on commit 5b12859 (confirmed by the user, 2026-12-11).
- [ ] Follow-up: `/readyz` reports a provider `available` when its key is set, even if the model is retired. Consider a live model check (or at least docs).
- [ ] Follow-up: the recorder (`scripts/record_replay.py`) has no repair re-prompt, unlike the router. Free models often exceed the 8-chunk_ids cap on S2, so consider adding the router's single repair retry.
- [ ] Follow-up (non-blocking): the vite build warns that the main chunk is >500 kB, and `.passthrough()` is deprecated in zod 4 (`.loose()`).

## 2. Phase status

| Phase | Code | Exit gate | Open items |
|---|---|---|---|
| 0 Bootstrap | [x] | [x] | gitleaks 0 locally; confirm on GitHub after push |
| 1 Diff engine | [x] | [x] | — |
| 2 LLM router | [x] | [x] | — |
| 3 State machine / gate API | [x] | [x] | TTL purge runs at startup only; spec says startup **and hourly** (§4) |
| 4 Frontend | [x] | [~] | Manual S1/S2/S3 walkthrough against the local backend not recorded |
| 5 Packaging / deploy | [x] | [~] | Docker + E2E green locally and on GitHub; Render live and E2E passes against it (2026-12-11); Vercel deploy + Render CORS update open |
| 6 Live ingest / SSRF / PII | [x] | [ ] | Tests pass locally (294 backend / 23 frontend per last checkpoint), npm audit/gitleaks now clean locally; v0.9 not deployed |
| 7 P1 stretch | [ ] | [ ] | Go/no-go rule says skip while any P0 gate is open |
| 8 Telemetry / benchmark / 9 deliverables | [ ] | [ ] | Nothing started (see §5) |
| 9 Freeze / submit | [ ] | [ ] | — |

## 3. Human-only actions (blocking)

- [x] **(H)** Record `replay_call1.json` for S1 and S2 (done 2026-12-11 with Gemini 3.1/3.5 Flash-Lite, see §1; committed in 5b12859).
- [ ] **(H) DECISION NEEDED: Gemini unpaid tier vs EEA users.** The Gemini API terms (effective March 23, 2026, read 2026-12-11) say under *Use Restrictions*: "You may use only Paid Services when making API Clients available to users in the European Economic Area," Switzerland or the UK. The deployed demo serves judges in France on the team's unpaid Gemini key, and paid credits break rule R1.2. Options: (a) make Groq the only server-side provider on Render (add `GROQ_API_KEY`, drop Gemini from the deployed chains) and keep Gemini for local and BYOK use; (b) ask the HETIC organizers whether unpaid Gemini is acceptable; (c) keep it and state the risk. Not a legal opinion: read the full clause first. `docs/responsible-ai.md` carries a `TODO(team)` until this is decided. On the plus side, the same terms apply the paid data-use rules (no product improvement from prompts) to EEA/CH/UK users.
- [ ] **(H)** Verify free-tier RPM/TPM/RPD and data-use terms for `gemini-3.1-flash-lite` and `gemini-3.5-flash-lite` in AI Studio, then update `limits:` / `checked_at` in `llm_providers.yaml` and `docs/ai-disclosure.md`.
- [ ] **(H)** Add a free `GROQ_API_KEY` on Render (more than optional now). Groq is the primary provider, and without it every live run starts on fallbacks. The demo chaos toggle only fakes a 429 on `groq_gpt_oss_120b` (`chaos.py:19`), so without the key the video's "Groq 429 → Gemini fallback" shot shows nothing. It also matters for the Gemini decision above.
- [x] **(H)** Render backend: https://rivaldiff.onrender.com (Frankfurt, free), `GEMINI_API_KEY` set, `GIT_SHA=b5b70de…` matches main. Verified 2026-12-11:
  - `/healthz` and `/readyz` 200; both Gemini providers available; no open circuits.
  - PR #3 is live: 64 KiB cap returns 413 (also for chunked bodies) with CORS headers; `POST /api/runs` accepts >64 KiB (cap ≈2.4 MiB).
  - S3 → `NO_MATERIAL_CHANGE` with 0 LLM calls; `audit.json` passes `scripts/verify_audit.py` (6 events, chain OK); `DELETE` → 204, then 404.
  - S1 and S2 replay → `AWAITING_HUMAN_REVIEW` with 3 signals each; premature `/synthesize` → 409.
  - **Playwright E2E passes against Render** (local vite with `VITE_API_BASE_URL` / `VITE_DEV_API_PROXY` = Render): Gate, live Gemini synthesis, draft review, audit verification.
- [ ] **(H)** Vercel Hobby (being set up on the friend's account, which owns the repo): set `VITE_API_BASE_URL=https://rivaldiff.onrender.com` **before** the first build, then add the Vercel URL to Render's `CORS_ALLOWED_ORIGINS` (keep `http://localhost:5173` for local testing) and redeploy Render.
- [ ] **(H)** After Vercel: run S1/S2/S3 from an incognito window on the Vercel URL (Phase 5 exit gate).
- [ ] **(H)** Update `GIT_SHA` on Render by hand on every release (it must equal `v1.0-submission` at the end).
- [ ] Note: `/readyz` shared quota shows `gemini_31_flash_lite: 200` vs `gemini_35_flash_lite: 800`. The values come from the copied, unverified `limits:` (rpd 250 / 1000 × 0.8). The primary Gemini fallback carries the lower guess, so verifying the real limits matters.
- [ ] **(H)** Phase 0 leftovers if not already done: `main` branch protection, a Day-0 record of free-tier limits and data terms (with date), and the fictional-name collision search.
- [ ] **(H)** Recruit benchmark participants (P1–P3 + 2 backups); internal pilot on Day 6.
- [ ] **(H)** Team table in README: real legal names (currently "Member A–D … complete with legal name").

## 4. Security / compliance gaps (blueprint §10.7, §10.2)

- [x] SSRF guard with per-hop re-validation, IP pinning, ports 80/443, CGNAT/metadata blocks (`url_guard.py`, `fetcher.py`)
- [x] RFC 9309 robots.txt, bot-wall stop, zero cookies, 2 MB cap, content-type allowlist
- [x] PII scrubbing before persistence/LLM, plus a `pii_redacted` audit event
- [x] BYOK header stripped from the ASGI scope (`main.py`); structlog redaction
- [x] Vercel CSP, nosniff and no-referrer headers; 200 KB pasted-baseline limit
Small security fixes done 2026-12-11 (merged in PR #3, b5b70de). Backend 300 passed (294 + 6 new), ruff/mypy clean, E2E green against the rebuilt compose stack, gitleaks 0.
- [x] **Crawler UA URL:** now `RivalDiffBot/1.0 (+https://github.com/CloaXy14/RivalDiff#crawling-policy)` in `url_guard.py` and README:183. The robots.txt product token `RivalDiffBot` is unchanged. Blueprint/Phase.md keep the `<org>` template placeholder.
- [x] **Hourly TTL purge:** the FastAPI lifespan in `main.py` runs `purge_expired_periodically()` every 3600 s in a worker thread and logs `ttl_purge` / `ttl_purge_failed` (errors don't stop the loop). The startup purge is kept. Test: `test_purge_loop_repeats_and_survives_errors`.
- [x] **Request body cap:** `app/core/body_limit.py` (`BodySizeLimitMiddleware`) returns `413 {"error":"payload_too_large","max_bytes":N}`. Limits: 64 KiB on all routes; `POST /api/runs` gets 2,523,136 B (3 URLs × 2 pasted fields × 200 KiB × 2 for JSON escaping + 64 KiB). The per-field 200 KiB paste check in `routes_runs.py` still applies. Chunked bodies are buffered up to the limit (raising mid-stream would be turned into a 400 by FastAPI's body parser). It sits inside CORS, so 413s carry CORS headers (verified live). Tests: `tests/unit/test_body_limit_and_purge.py`.
- [x] **Dependabot:** `.github/dependabot.yml`, weekly for uv `/backend`, npm `/frontend`, npm `/e2e` and github-actions, with minor/patch grouped. Note: pause or ignore non-security Dependabot PRs after the Dec 16 feature freeze. Dependabot alerts must also be enabled in the repo's Settings → Code security **(H)**.
- [x] **PR template:** `.github/pull_request_template.md` with the Appendix A DoD and the AI-disclosure checkbox (§11.3).
- [x] gitleaks at 0 on full history (PR #1; re-checked 2026-12-11)
- [x] Privacy notice linked in the SPA footer → `docs/responsible-ai.md#privacy-notice` (2026-12-11). The link never existed (the earlier note called it broken). It points to the GitHub blob URL on `main`, so it resolves once the branch is merged.

## 5. Phase 8: telemetry, benchmark and deliverables (started 2026-12-11; uncommitted)

- [x] `scripts/measure_runs.py` (`make measure`; needs a running backend, `--base-url` defaults to `http://127.0.0.1:8000`). Drives the public API: demo scenario (live, chaos off) → canonical gate decisions (S1 per §7.4, S2 Counter-Position per §7.5) → submit → synthesize. Writes the raw per-attempt `docs/benchmark/token_runs.csv`, plus `token_stats.csv` and `docs/ai-disclosure.generated.md`; `--from-raw` re-aggregates without new calls. Replayed attempts are excluded from tokens. An ungrounded threat is parked as needs-more-evidence (the harness never ticks the human quote check). `time_on_signal_ms=0` (these runs never feed cognitive metrics). Refuses to run when `/readyz` shows no provider.
  - Validated 2026-12-11: zero-cost dry run (keyless stack: S1/S2 → draft review via replay + template, S3 short-circuit) and 1 real keyed repeat per scenario (output to scratch only, **not committed**). S1 run 3,326 in / 1,966 out tokens, 2 calls, saved 80.4% clean / 94.7% raw; S2 run 7,784 / 2,339, 3 attempts (Call 1 `schema_invalid`, then the repair re-prompt succeeded), saved 84.5% / 96.0%; S3 0 calls, 100%.
- [x] `scripts/benchmark_report.py` → `docs/time-saved-report.md` from `raw_timings.csv` + `quality_scores.csv`. Validates condition/scenario/total, per-scenario medians, Δ s / Δ %, overall median, split-phase tables, gate time, help requests, blind quality table, labelled weekly extrapolation (3 competitor checks), limitations including the §10.8 sentence. **Exits 1 and writes nothing when the CSV has no runs.**
- [x] Benchmark kit: `docs/benchmark/{protocol.md, consent_form.md, how_rivaldiff_works.md, task_cards/task.md, task_cards/deliverable_template.md}`, plus header-only `raw_timings.csv` and `quality_scores.csv`. The protocol defines splits as cumulative seconds and the grading ground truth (S1 4 groups, S2 5, S3 0 → 1/0).
- [x] Tests: `backend/tests/unit/test_phase8_scripts.py` (18; every canonical rationale passes `SignalDecisionIn` validation). Backend 318 passed; ruff and strict mypy clean on the scripts.
- [x] `docs/architecture.{mmd,svg,png}` (2026-12-11): written from the code at 9572004, not copied from blueprint §2.1. It shows 3 ingest paths (demo, live, paste), the request guards, Call 1 replay (replay mode plus the demo-only fallback), the template gap-fill, and drafts going to SQLite with the browser polling the run JSON. Wayback is left out (Phase 7). `make diagram` works again: mermaid-cli 12 dropped `-w`, so `export_diagram.sh` now passes `--size 2400` and falls back to `npx -p @mermaid-js/mermaid-cli@12.2.0`. Test and blueprint/Phase.md export notes updated; 6/6 script tests pass.
  - [ ] Replace the embedded Mermaid in blueprint §2.1 with `docs/architecture.mmd` (they differ now)
  - [ ] Embed `docs/architecture.png` in README (§11.1 done criterion) and update the README "Phases 7–9" row
  - [ ] Devpost gallery: the diagram is portrait (1379×2400); use a landscape export of the README 5-stage diagram there and link the full one. Use the PNG, not the SVG (its labels are HTML that some viewers don't show).
- [x] `docs/responsible-ai.md` (2026-12-11, branch `docs/responsible-ai`): privacy notice, data inventory, safeguards, crawling policy, dated provider quotes (Gemini terms effective 2026-03-23; Groq Services Agreement 2026-06-22 §4.2 "not permitted to use Inputs or Outputs for training"; OpenRouter privacy 2026-12-02), F1–F18 with a Built/Partial/Documented status, bias table, security summary, verbatim §10.8 limitations. Every claim checked against the code. Open: one `TODO(team)` (Gemini EEA, see §3). Quotes are excerpts of at most 125 characters; re-read the full clauses on the Day 8 re-check.
  - Spec items found **not built** (stated as such in the doc; fix or leave documented): F4 double fetch (P1); F5 "Fetched from the EU (Frankfurt)" note under price diffs; F14 static offline replay (P1); F15 free-tier notice only under the rationale field, not under positioning or paste fields; F17 minor changes listed only on the No-change screen, not in the gate; §10.6 hard 0.9 confidence cap (only the 0.35 overconfidence-gap warning exists). F15 and F5 are small frontend changes.
  - Blueprint §10.4's Groq line ("does not use API inputs to train") was unsourced; it is now backed by Services Agreement §4.2.
- [ ] `docs/human-judgment.md`, `docs/devpost-page.md`, `docs/demo-video-script.md`, `docs/fr/README.fr.md`
- [ ] `docs/ai-disclosure.md`: embed the generated token table, dated free-tier limits, and every dev-time AI tool used (including Claude Code for this work)
- [ ] **(H)** Day 8 (Dec 16): after the prompt freeze and limit re-check, run `make measure` (or `python scripts/measure_runs.py --base-url https://rivaldiff.onrender.com`) with live keys and commit the 3 outputs. Budget: about 15 runs ≈ 70k Gemini tokens; the default `--delay 10` keeps it under free-tier RPM.
- [ ] **(H)** Benchmark sessions (Latin square P1–P3, protocol.md), blind grading, commit the CSVs, run `python scripts/benchmark_report.py`; delete recordings by Dec 16.
- [ ] **(H)** Record the ≤3:00 video, second-member secret check, EN `.srt` captions.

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

1. ~~Clear CI~~ done (PR #1). ~~E2E~~ done (5b12859, green on GitHub).
2. ~~Small security fixes~~ done (PR #3, b5b70de). **(H)** Enable Dependabot alerts in repo settings if not done.
3. **(H)** Deploy to Render + Vercel and verify prod (replays + E2E already done) → closes Phases 5–6 (M2/M3).
4. Phase 8: ~~scripts + benchmark kit~~ done (merged in PR #10); ~~architecture diagram~~ done (2026-12-11); ~~responsible-ai.md + footer link~~ done (2026-12-11, branch); **(H)** decide the Gemini EEA question (§3); next: the remaining docs, then real measurement (Day 8) and benchmark sessions.
5. Phase 7 only if time remains before Dec 16 20:00 feature freeze.

## Checks run in this review

- gitleaks v8.21.2 (Docker, read-only mount): 1 finding (`generic-api-key`, test_router_chaos.py:368)
- `npm audit --audit-level=high` (frontend): fails with 1 critical, 3 high and some moderate advisories, as listed above
- GitHub Actions API: CI and E2E conclusions/annotations for the last 3 commits
- Not re-run in this review: pytest, vitest, ruff, mypy, build. The numbers above come from the previous checkpoint (294 backend / 23 frontend passing); the CI Backend job is green on dc7f48c.
