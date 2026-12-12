# Responsible AI

RivalDiff reads public competitor web pages, finds what changed, and asks free-tier AI models to classify those changes. A founder then decides what each change means before any strategic draft is written. This page explains what data that touches, where it goes, how it can fail, and what we have not solved.

Every statement below describes the code as built (checked against `main` on 2026-12-11), not a plan. Where something from the design spec ([`blueprint.md`](../blueprint.md) §10) is not built, the tables say so.

## Contents

- [Privacy notice](#privacy-notice)
- [Data inventory](#data-inventory)
- [Privacy safeguards](#privacy-safeguards)
- [Crawling policy](#crawling-policy)
- [Free-tier provider data use](#free-tier-provider-data-use)
- [Failure modes](#failure-modes)
- [Bias and cognitive risks](#bias-and-cognitive-risks)
- [Security controls](#security-controls)
- [Limitations](#limitations)

## Privacy notice

**Who runs this.** RivalDiff is a student hackathon project (HETIC 2026, see the [README team section](../README.md#team)). It is a demo, not a commercial service.

**What we collect.** No accounts, no cookies, no analytics, no third-party scripts. The app stores only what you send it to run an analysis: the URLs or pasted page text, your positioning, your verdicts and rationales, and the drafts. Your IP address is held in memory for rate limiting only. The hosting platform (Render) keeps its own access logs under its own policy.

**Where it goes.** Runs are stored in a SQLite file on our backend in Frankfurt (EU). Only the *changed* parts of a page, and later the signals you approved with your positioning and rationales, are sent to a free-tier AI provider (see [provider data use](#free-tier-provider-data-use)). Full pages and raw HTML are never sent.

**How long.** Runs are deleted automatically after 7 days, or earlier if the free server restarts. You can delete a run at any time with the delete button on the Audit page, which removes the run and everything attached to it.

**What you should not type.** Anything sent to a free AI tier may be kept and read by the provider. Do not enter confidential or personal information in the positioning, rationale or paste fields. If your positioning is sensitive, self-host RivalDiff with a local Ollama model so no text leaves your machine.

**Your API key.** If you use "bring your own key", the key stays in your browser's memory, is sent only as a request header, is removed from the request before anything is logged, and is never stored or exported.

**Contact.** Open an issue on the [GitHub repository](https://github.com/CloaXy14/RivalDiff/issues).

## Data inventory

| Data | Source | Personal data? | Where it is processed and stored | Retention |
|---|---|---|---|---|
| Competitor page text (before and after snapshots) | Public pages fetched at the founder's request, pasted by the founder, or synthetic demo fixtures | Not intended. Emails, phone numbers, social handles and testimonial blocks are removed before storage and before any AI call | SQLite on Render (Frankfurt). Only changed chunks go to the AI provider | 7 days or until restart; deletable at any time |
| Founder positioning, verdicts, rationales | Typed by the founder | Only if the founder types it | SQLite. Positioning and approved rationales go to the AI provider for the drafting call | 7 days; deletable |
| BYOK API key | The founder | Credential | Browser memory, then one request header, then an in-memory provider object | One request; never stored, logged or exported |
| IP address | Each HTTP request | Yes (online identifier) | In-memory rate-limit counter (6 live runs per IP per hour). Render's platform logs are outside our control | Our app: memory only, one-hour window |
| Telemetry (tokens, latency, provider, model) | The system | No | SQLite and the audit export | 7 days |
| Benchmark data | Study participants | Pseudonymous (P1–P3) | Team laptops; aggregated CSVs in the repository | Screen recordings deleted after scoring; CSVs kept. See the [consent form](benchmark/consent_form.md) |

## Privacy safeguards

| Safeguard | Where in the code |
|---|---|
| Domain denylist: LinkedIn, Facebook, Instagram, X/Twitter, TikTok, Threads, Reddit, YouTube, Pages Jaunes, GitHub user profiles, Crunchbase people, Société.com and Pappers executive pages. URLs with a username in them are rejected | [`config/denylist.yaml`](../backend/app/config/denylist.yaml), [`url_guard.py`](../backend/app/ingest/url_guard.py) |
| Path denylist: `/team`, `/about/team`, `/people`, `/careers`, `/jobs`, `/author/`, `/blog/author`, `/profile`, `/users/`, `/u/`, `/members` | same |
| Testimonial, review, author, team-member, avatar and byline blocks removed during extraction | [`extractor.py`](../backend/app/ingest/extractor.py) |
| Emails, phone numbers and `@handles` replaced with `[REDACTED_EMAIL]`, `[REDACTED_PHONE]`, `[REDACTED_HANDLE]` before storage and before any AI call. The audit log records counts only | [`pii.py`](../backend/app/ingest/pii.py) |
| No cookies sent or stored, no logins, no paywalled content | [`fetcher.py`](../backend/app/ingest/fetcher.py) |
| Data minimization: the classification call gets changed chunks only (at most 24); the drafting call gets approved signals and founder text only | [`telemetry.py`](../backend/app/core/telemetry.py), [`orchestrator.py`](../backend/app/core/orchestrator.py) |
| 7-day TTL purge at startup and every hour; `DELETE /api/runs/{id}` removes a run and all its rows | [`main.py`](../backend/app/main.py), [`routes_runs.py`](../backend/app/api/routes_runs.py) |
| BYOK key header stripped from the request before routing and logging; log redaction of key patterns | [`main.py`](../backend/app/main.py), [`redaction.py`](../backend/app/core/redaction.py) |
| Local mode: set `OLLAMA_BASE_URL` to use a self-hosted open-weight model | [`llm_providers.yaml`](../backend/app/config/llm_providers.yaml) |

## Crawling policy

- **User agent:** `RivalDiffBot/1.0 (+https://github.com/CloaXy14/RivalDiff#crawling-policy)`. We never pretend to be a browser.
- **robots.txt (RFC 9309):** checked before every fetch. A 4xx response means allowed; a 5xx or network error means the whole site is treated as disallowed. Up to 5 redirects are followed for robots.txt.
- **Volume:** one request per URL per run, at least 1 second between requests to the same host, at most 3 URLs per run, at most 6 live runs per IP per hour.
- **Bot walls:** a 403, 429 or 503 response with challenge markers (for example a CAPTCHA page) stops the fetch. We never retry or bypass it; the founder is offered paste mode instead.
- **Opting out:** site owners can block `RivalDiffBot` in their robots.txt.

## Free-tier provider data use

**Design assumption:** anything sent to a free tier may be kept and read by the provider. RivalDiff only sends public competitor diffs and the founder's business text, so that assumption is acceptable for the demo. Founders with sensitive positioning should use local mode.

The quotes below are short verbatim excerpts, retrieved on **2026-12-11**. Read the full terms at the linked pages.

### Google AI Studio / Gemini API (unpaid tier)

Source: [Gemini API Additional Terms of Service](https://ai.google.dev/gemini-api/terms) (now served at `aistudio.google.com/docs/terms`), effective March 23, 2026.

Under *Unpaid Services → How Google Uses Your Data*, Google says it "uses the content you submit to the Services and any generated responses to provide, improve, and develop" its products, and that "human reviewers may read, annotate, and process your API input and output". It adds: "Do not submit sensitive, confidential, or personal information to the Unpaid Services."

For users in the EEA, Switzerland and the UK, the same section says "the terms under "How Google uses Your Data" in "Paid Services" apply to all Services", and the paid terms state that "Google doesn't use your prompts" "or responses to improve our products".

Under *Use Restrictions*: "You may use only Paid Services when making API Clients available to users in the European Economic Area," Switzerland or the United Kingdom.

> **TODO(team):** this restriction affects the deployed demo, which serves users in France on the team's unpaid Gemini key. The team has to decide how to handle it before the feature freeze (see `HANDOFF.md`). Replace this note with the decision.

### Groq (free tier)

Sources: [Groq Services Agreement](https://console.groq.com/docs/legal/services-agreement), last modified June 22, 2026; [Your Data in GroqCloud](https://console.groq.com/docs/your-data) (no date shown).

Services Agreement §4.2: "Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models" "unless explicitly granted permission or instructed by Customer."

Your Data page: "By default, Groq does not retain customer data for inference requests." Inputs and outputs may be logged temporarily for reliability and abuse monitoring: "These logs are retained for up to 30 days, unless legally required to retain longer." Data is kept in "Google Cloud Platform (GCP) buckets located in the United States."

### OpenRouter `:free` models (optional, off on the deployed demo)

Sources: [Privacy and logging](https://openrouter.ai/docs/features/privacy-and-logging) (no date shown); [Privacy policy](https://openrouter.ai/privacy), last updated December 2, 2026.

"Some Model Providers may use your Inputs and Outputs for model training or improvement." Account settings control whether requests may be routed "to providers that may train on your data (according to their own policies)", and "There are separate settings for paid and free models."

Our mitigation: OpenRouter is only used when a key is configured, and the deployed demo has none. Anyone enabling it should turn off training providers in their OpenRouter privacy settings.

### Ollama (self-hosted)

Nothing leaves the machine. Recommended for sensitive positioning.

## Failure modes

Status: **Built** = in the code with tests; **Partial** = the main mitigation is built but part of the spec is not; **Documented** = cannot be detected, only explained.

| # | Failure | How it is detected | Mitigation and what the founder sees | Status |
|---|---|---|---|---|
| F1 | JavaScript-only page returns an empty shell | `low_content` flag on extraction | Founder is told the page renders with JavaScript and offered paste mode | Built |
| F2 | Bot protection or CAPTCHA | 403/429/503 with challenge markers | Fetch stops, no bypass; paste mode offered | Built |
| F3 | robots.txt disallows the page | robots.txt check | URL skipped with an explanation; paste mode offered | Built |
| F4 | A/B test variant captured | Not detectable from one fetch | The AI must give a "why you might ignore this" counter-interpretation (`ab_test` is one option); "Needs more evidence" verdict. The planned double fetch 60 s apart is not built | Partial |
| F5 | Regional or currency pricing | Backend fetches from Frankfurt | `regional_variation` counter-interpretation. The planned "Fetched from the EU" note under price diffs is not built | Partial |
| F6 | Temporary promotion | Promo keywords in the lexicon | Chunk is flagged as a possible promo in the gate | Built |
| F7 | Prices in images, canvas or PDFs | Not detectable | Paste mode; stated in the limitations | Documented |
| F8 | Full redesign (same offer, new layout) | More than 40 material chunks | Redesign warning; only the top 24 chunks go to the AI, the rest are listed as not analyzed | Built |
| F9 | AI misclassifies or overstates severity | Human gate; overconfidence warning | The founder's verdict is the one that counts, and must come with a rationale | Built |
| F10 | AI fabricates or paraphrases a quote | Exact-match citation verifier | "Unverified" badge; the founder must confirm the quote manually before it can count | Built |
| F11 | AI misses a material change | Coverage check of cited chunks | Uncovered chunks listed in the gate; the founder can promote a missed chunk to a signal | Built |
| F12 | Prompt injection in a competitor page | Page text sent inside data tags; strict JSON schema; provenance set by code, not the model | Covered by an injection fixture test; the injected text appears as ordinary page content | Built |
| F13 | Free-tier rate limit or outage | Router | Fallback chain of 6 models; demo mode falls back to a recorded replay, live mode to "AI unavailable" with retry or BYOK; drafting falls back to templates. The Frugality Meter shows the path taken | Built |
| F14 | Free server cold start or restart wipes SQLite | `/healthz` latency; 404 on an old run | Cold-start banner; audit exports are downloaded to the founder's machine. The planned static offline replay is not built | Partial |
| F15 | Founder pastes confidential data | Not detectable | Warning under the rationale field; local mode. The warning is not yet shown under the positioning and paste fields | Partial |
| F16 | Non-English page | `<html lang>` | Non-English language shown in the gate; English and French keywords only | Built |
| F17 | Subtle change below the 0.45 threshold | Score below threshold | Minor changes are listed on the "No material change" screen. They are not listed in the gate when other changes were material | Partial |
| F18 | Comparative-advertising risk in drafts | Competitor-name and superlative checks | Draft flagged; every draft stays `DRAFT` until the founder accepts, edits or rejects it | Built |

## Bias and cognitive risks

| Risk | Source | Mitigation |
|---|---|---|
| Severity inflation | Models tend to treat any change as important | Mandatory counter-interpretation with equal visual weight; deterministic evidence-strength score; a warning when the model's self-reported confidence exceeds evidence strength by more than 0.35. (The spec's hard 0.9 confidence cap is not built.) |
| Enterprise or US-centric framing | Training-data skew | Severity is judged against the founder's own positioning; the strategic stance is always the founder's choice |
| English-centric reasoning | Model and keyword bias | French keywords in the lexicon; other languages are a stated limitation |
| Anchoring on the AI's reading | Human factor | The founder records a blind gut verdict before seeing the AI's view; gut-to-final changes are measured in the audit log's cognitive metrics |
| Rubber-stamping | Human factor | A 20–280 character rationale is required and generic or copied rationales are rejected; decisions are per signal, with no "approve all" |
| Evaluation bias (the team wrote the scenarios) | Our process | Must-detect lists written before prompt tuning; blind grading; external benchmark participants |

## Security controls

- **SSRF:** http/https only, ports 80 and 443, DNS resolution with private, loopback, link-local, CGNAT, multicast and cloud-metadata addresses rejected, re-checked on every redirect (at most 3), IP pinned for the connection, 2 MB body cap, HTML or plain text only.
- **Abuse:** per-IP rate limit, 64 KiB request body cap (about 2.4 MiB for run creation with pasted pages, 200 KB per pasted field), a shared quota guard on the free keys.
- **Secrets:** environment variables only; gitleaks in pre-commit and CI; log redaction; BYOK key never stored.
- **Web:** CORS allowlist; Content-Security-Policy, `nosniff` and `no-referrer` headers on the frontend; React escaping only.
- **Supply chain:** locked dependencies, `pip-audit` and `npm audit` in CI, Dependabot.
- **Audit:** every state change, AI attempt, redaction count and human decision is appended to a SHA-256 hash-chained log that anyone can verify with [`scripts/verify_audit.py`](../scripts/verify_audit.py).

## Limitations

> RivalDiff compares public web pages; it cannot see prices behind logins, in images or PDFs, or on pages that only render with JavaScript (paste mode covers those). It cannot tell an A/B test or a regional price from a permanent change with a single fetch, so it says so explicitly and asks you to decide. Its AI classifications come from free-tier models that make mistakes; every quote is checked against the source, but interpretations are opinions, and its self-reported confidence is not calibrated. Severity is relative to the positioning you enter. Copy suggestions are drafts that may need legal review before publication, especially if they name a competitor. The time-saved figures come from a small benchmark (3 participants, synthetic scenarios) and should be read as indicative.
