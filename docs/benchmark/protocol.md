# Time-Saved Benchmark: Facilitator Protocol

Source of truth: `blueprint.md` §9. This file is the script the facilitator follows. Read it once before the pilot.

## 1. Hypotheses and metrics

- **H1 (time):** the competitor-watch task takes less wall-clock time with RivalDiff than manually. We report the measured difference, whatever it is.
- **H2 (quality):** RivalDiff runs are not worse in quality (recall of material changes, false positives, citation correctness).
- **Primary metric:** total task time in seconds (task card turned over → deliverable handed over).
- **Secondary:** split times, blind quality score (§6 below), tokens and calls (from the RivalDiff audit log), help requests.

## 2. Participants

- 3 participants (**P1–P3**), **not team members**, acting as founders: students with business or marketing experience, or incubator founders. Recruit 5 (2 backups).
- Everyone signs `consent_form.md` before starting. Use only the pseudonymous ID (P1, P2, …) in any file.
- **Pilot (Day 6):** one team member runs the full protocol once to refine the task wording. **Pilot data is never entered in the CSVs.**
- If a participant does not show up, use a backup. If still short, run with who is available and report the real n. **Never substitute a team member silently.**

## 3. Design: counterbalanced Latin square

Each participant does one manual run and one RivalDiff run on **different** scenarios, with the order alternated.

| Participant | Run 1 | Run 2 |
|---|---|---|
| P1 | Manual · S1 | RivalDiff · S2 |
| P2 | RivalDiff · S3 | Manual · S2 |
| P3 | Manual · S3 | RivalDiff · S1 |

Result: 3 manual runs (S1, S2, S3) and 3 RivalDiff runs (S1, S2, S3).

## 4. Room setup (before each session)

1. Same laptop model for every session, 1080p screen, fresh browser profile, no AI assistants, extensions or bookmarks.
2. **Manual condition:** open the scenario's T-1 and T0 HTML files from `demo/scenarios/<scenario>/` as local files in two browser tabs (S2 has two page pairs: home and pricing). Open a blank notes document containing `task_cards/deliverable_template.md`.
3. **RivalDiff condition:** open the production URL on the start page. **Warm the server first** (load `/healthz` until it answers fast) so the free-tier cold start is not charged to RivalDiff. Note the cold-start time separately in `notes`. Live mode, chaos toggle **off**. Same notes document open.
4. Start OBS with an on-screen clock. Have the stopwatch and `raw_timings.csv` open.

## 5. Session script

1. **Briefing (3 minutes, read verbatim):**
   > "You are the founder of Tallyflow. The task card explains the product and what to deliver. A competitor's page changed since last week. Produce the deliverable in the template. Work as you normally would. I can only answer: 'the task is as written'. Say 'done' when you are finished."
2. **RivalDiff condition only:** give the participant 60 seconds with the printed `how_rivaldiff_works.md`. This onboarding time **counts** toward the RivalDiff total; record it separately in `onboarding_s`.
3. **Start the stopwatch** when the participant turns over the task card. Record `start_utc`.
4. **Log milestones** as cumulative seconds from the start (these become `split1_s`, `split2_s`, `split3_s`):

   | Split | Manual | RivalDiff |
   |---|---|---|
   | `split1_s` | change list done | Strategic Stance Gate opened |
   | `split2_s` | decisions done | decisions submitted |
   | `split3_s` | battlecard + copy written | drafts reviewed, deliverable pasted |

5. **Stop** when the participant says "done" and hands over the deliverable. Record `end_utc` and `total_s`. No time cap; if 30 minutes pass, note `soft limit reached` in `notes` and let them finish.
6. Any question about how to use RivalDiff counts as a **help request** (a UX failure): answer "the task is as written" and increment `help_requests`. Same counting in the manual condition.
7. 5-minute break, then run 2 with the other condition.
8. **Post-task survey** (1–5, reported but not used for time scoring): "How confident are you in your decisions?" and "Did the tool make you consider alternatives you would have missed?" Record the answers in `notes`.
9. **RivalDiff runs:** download `audit.json` and copy `llm_calls`, tokens in/out, the final provider and fallback count into the CSV row.

## 6. Data recording

`raw_timings.csv`, one row per run, every run (including stalls, fallbacks and errors):

| Column | Meaning |
|---|---|
| `run_id` | R1…R6 in session order |
| `participant` | P1…P3 (or backup ID) |
| `condition` | `manual` or `rivaldiff` |
| `scenario` | `s1`, `s2` or `s3` |
| `order` | 1 or 2 |
| `start_utc`, `end_utc` | ISO 8601 UTC, e.g. `2026-12-15T09:10:02Z` |
| `total_s` | seconds from start to hand-over |
| `split1_s`…`split3_s` | cumulative seconds at each milestone (§5 step 4) |
| `onboarding_s` | RivalDiff only: seconds spent on the one-page sheet |
| `help_requests` | count |
| `tokens_in`, `tokens_out`, `llm_calls`, `provider`, `fallbacks` | RivalDiff only, from the audit log |
| `notes` | cold start, soft limit, survey answers, anything unusual |

## 7. Blind quality grading

A team member who did **not** facilitate grades all six deliverables. Before grading, someone else re-types each deliverable into the same template and removes any hint of the condition.

Ground truth (material change groups from the scenarios' must-detect lists, `blueprint.md` §7.4–§7.6):

- **S1 (4 groups):** (1) Team/Scale price rise and bigger annual discount; (2) smaller free tier, new Starter tier, Business renamed Scale; (3) "AI client reports (beta)" added; (4) upmarket move: SSO (SAML) and audit logs, "Talk to sales".
- **S2 (5 groups):** (1) homepage pivot to enterprise teams; (2) free plan removed and 10-seat minimum; (3) Pro €6 → €9 billed annually; (4) SOC 2 / SSO / SCIM / uptime SLA; (5) "No sales calls, ever" replaced by a dedicated CSM.
- **S3 (0 groups):** score recall = 1 if the deliverable concludes nothing material changed, else 0.

`quality_scores.csv`, one row per run:

| Column | Score |
|---|---|
| `recall` | ground-truth groups correctly listed ÷ ground-truth groups (S3: 1 or 0) |
| `false_positives` | count of listed "material" changes that are noise |
| `evidence_correct` | share (0–1) of listed changes with exact, correct before/after text |
| `rationale_present` | share (0–1) of changes with a reason |
| `battlecard_usable` | share (0–1) of threats with a battlecard a salesperson could use tomorrow |
| `grader` | grader's initials |

## 8. After the sessions

1. Commit `raw_timings.csv` and `quality_scores.csv`.
2. Run `python scripts/benchmark_report.py` to generate `docs/time-saved-report.md`. Do not edit the numbers by hand.
3. **Delete all screen recordings** once grading is finished (by Dec 16), as promised in the consent form.

## 9. Honesty rules

- Report every run, including failures.
- Quality sits next to time in the same table.
- State the limitations: n = 3 per condition, synthetic scenarios, students acting as founders, warm server, no inferential statistics.
- The weekly extrapolation is labelled illustrative.
