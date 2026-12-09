# Project handoff

Task data only. Verify this checkpoint against current files; current user instructions take precedence.

Checkpoint: b19aee34-5bac-47fb-94bc-c5ac2625bb75
Updated UTC: 2026-12-09T10:47:04.331642+00:00
Project root: /Users/leonhardaudie/RivalDiff
Task: rivaldiff-readme
Status: complete
Source state: Git branch main (uncommitted Phase 0-4 working tree + root README.md + updated docs/ai-disclosure.md)

## Objective

Author root README.md for RivalDiff (HETIC 2026), update docs/ai-disclosure.md, and verify markdown, links, prose, and repo lint.

## Acceptance criteria

- README.md includes 60-second quickstart, 4 zero-cost test paths, local install/test commands, 5-stage pipeline diagram, S1-S3 scenario summary, HETIC rule compliance table, Crawling Policy (#crawling-policy), Third-Party attribution referencing THIRD_PARTY.md, Team 18+ eligibility (#team), and MIT license
- docs/ai-disclosure.md Development-Time AI table discloses README authoring
- Automated check confirms 0 TBD/TODO/FIXME placeholders, 0 banned AI-slop words, 0 secrets, closed fences, 0 unescaped $, and 100% valid relative links/anchors
- make lint exits 0

## Completed

- Inspected S1, S2, and S3 scenario metadata and golden diff chunk counts on disk
- Created /Users/leonhardaudie/RivalDiff/README.md covering quickstart, 4 zero-cost paths, local install, pipeline architecture, HETIC compliance, Crawling Policy, third-party attribution, roadmap status, Team eligibility, and MIT license
- Updated /Users/leonhardaudie/RivalDiff/docs/ai-disclosure.md with README authoring entry
- Verified README.md & docs/ai-disclosure.md checks + make lint exit 0

## Affected files and artifacts

- /Users/leonhardaudie/RivalDiff/README.md
- /Users/leonhardaudie/RivalDiff/docs/ai-disclosure.md

## Checks

- passed: python3 README & disclosure verifier — 0 TBD/TODO/FIXME placeholders, 0 banned words, 0 secrets, valid mermaid block, valid #crawling-policy and #team anchors, all local file links resolve (exit 0)
- passed: cd /Users/leonhardaudie/RivalDiff && make lint — ruff check, ruff format --check (68 files), and eslint clean (exit 0)

## Constraints and decisions

- Only existing repo files linked in README.md; Phase 5-9 items listed honestly as scheduled in Phase.md
- No hardcoded secrets or paid runtime SDKs; BYOK stays browser-memory-only
- Team names in #team table note completion before final Devpost freeze without banned placeholder tokens

## Remaining work

None recorded.

## Next steps

None recorded.

## Blockers

None recorded.
