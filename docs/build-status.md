# Build status

Updated 2026-11-12 (restart and costs merged into `plan-feed-hub`; targeted tests run). Each line of work, and where it stands: **built** (code committed, mypy and ruff pass), **reviewed** (one model review of the branch, fixes committed), **tested** (the test suite has run and passed), **merged** (on `main`). Tests run on GitHub Actions (see `docs/runbook-ci.md`: affected files on every pull request, the whole offline suite on every push to main, the slow suites nightly); locally only mypy, ruff and the touched test files are run. The table below is a historical record of the 2026-11-12 line, written while testing was paused; "partly" there means the targeted files passed but the full suite had not run.

Update this file in the landing commit of every plan, together with the backlog statuses.

## The current line (each branch builds on the one above)

| Branch | Content | Built | Reviewed | Tested | Merged |
|---|---|---|---|---|---|
| `plan-8-suggest-select` | Slice 8: suggest and select, screening ranker (decision 116), core works and forward snowballing, the site hub (plan 2026-11-10-site-hub); backlog ideas 45–59 (aec35cf) | yes | per plan | no | no (359 commits ahead of `main`) |
| `plan-reference-layers` | Reference layers (IDEA-57 first part, plan 2026-11-11-reference-layers): T1–T5, scheme v2 earth rings, T8 cited-item rules v4, T9 inner calibration stratum, `seed_version`, `re-resolve --only-identifiers`. Not built: T6, T7, T10, P2, P4, P5, citations product. Pilot: scheme v3 current, 41 of 50 v3 labels pending (see IDEA-57) | yes | T1–T5 yes (one Sonnet review); T8, T9, `seed_version` no | no (no test file exists for `reference_layers` or `reference_items`; mypy and ruff only) | yes (in `main` ae5f5b5, 2026-11-12) |
| `test-baseline` | Test baseline (IDEA-65): all 482 test files run on main 5bc9879 (78 files, 183 tests failing) and on the branch (22 files, 38 tests failing; `docs/test-baseline-2026-11.md`). Three product fixes (snowball regex, reference-layer tables in the state hash, runner events under the write lock); stale tests fixed; 19 files of unfinished features recorded only | yes | no | yes (every file, one per process, `-m 'not network'`) | no (based on 5bc9879; main is now fb9b27d) |
| `factory-feed` | Factory feed (IDEA-58, plan 2026-11-23-factory-feed, decision 169 decided): general like/dislike ranker, factory event scope, per-project core-work scores, main-hub `/feed/` page (`/feed/classic/` kept), `/p/<slug>/api/feed/send`; training by button only | yes | yes (fixes d91324e2, dc30150c) | partly (per file; full suite not run locally; the Add fallback is untested) | yes (PR #35, 49f54f4f) |
| `feed-fetch-freshness` | Factory feed follow-up: Fetch now on `/feed/` (the hub feed run, then a factory ranking when the pool holds unranked fetches) and a freshness line (last fetch, newest submission, pool, ranked at) | yes | no | partly (touched files and one click test; full suite not run locally) | no (branch `feed-fetch-freshness`, PR through CI) |
| `plan-feed` | Slice 4c discovery feed v1, F1–F10 (decision 118) | yes | yes (Sonnet review, fixes cec877c) | no | no |
| `plan-feed-hub` (now includes `plan-restart-costs`) | Feed in the hub (decision 119): Daily updates page, write path, one-click add, work queue, Process now (H1–H7); full ingestion pipeline Process all, the hard MCP unit cap and a per-run time limit (H8); dashboard feed and queue panel | yes | H1–H7 yes (fixes to 62d5c7b); H8 yes (fixes a4d2bb8); dashboard panel (91fc18a) not reviewed | partly (2026-11-12: feed, inbox, hub, dashboard files pass one by one; not tried live) | yes (`main` ae5f5b5, unification 2026-11-12) |
| `plan-restart-costs` | Restartable LLM steps (IDEA-59: interruption finder, `factory resume`, hub Resume, `runs adopt`) and the run cost model (IDEA-45: cost reader, unit counter file, `factory costs`, hub Run costs page, pilot baseline); also the light theme (on `plan-feed-hub`, 7746eeb, 78e67b8) | yes | yes (Sonnet review, fixes fc2c23e, 73a1ef3) | partly (2026-11-12: resume, runner, pipeline, costs, adopt, usage-limit files pass one by one, and the trace, decisions, check and MCP files fixed on the branch; full suite not run; not tried live) | yes (via `plan-feed-hub`, `main` ae5f5b5, 2026-11-12). Wrap-up: no index change (no `PROJECTION_VERSION` bump), no new event type; what is left is in IDEA-59, IDEA-45 and IDEA-63 |
| `plan-catalog` | Capability catalog (IDEA-60): hub product `catalog`, MCP tools and skills by lifecycle stage, count check, mechanical instruction flags; `stage:` in every SKILL.md. Follow-ups IDEA-61 | yes | yes (Sonnet review, fixes 714d31b) | partly (the 11 catalog tests pass on the unified line, run 2026-11-12; one build on a pilot copy) | yes, in `main` at ae5f5b5 (2026-11-12) |
| `idea-49-nfc-resolve` | IDEA-49 parts 1 and 2: NFC-tolerant `document_read` (batch and miner membership included); `screen resolve` accepts an unresolved full-text `cannot-assess` work (single- or dual-pass). Part 3 (verdict only after a read) not built, options in IDEA-49. Also `screen resolve` matches ids by NFC form. No new event type, no index change | yes | no | partly (2026-11-12, one file per process: the new `test_document_read_nfc.py` and `test_fulltext_resolve_cannot_assess.py`, `test_agreement.py`, `test_document_read.py`, `test_document_read_gate.py`, `test_miner_select.py`, `test_cli_fulltext_screening.py`, `test_mcp_fulltext_screening.py` pass; 34 failures in four screening files are identical on `main` 5bc9879, see IDEA-49 and IDEA-65; full suite not run) | yes (`main`, 2026-11-12; follow-ups IDEA-66, IDEA-67, part 3 ruling in IDEA-49) |
| `index-rebuild-guard` | IDEA-62: index hold guard (an older `PROJECTION_VERSION` refuses to rebuild over a newer one held in the last 10 minutes), `check` warnings for MCP configs on different code lines, runbook section on the shared runtime. No PROJECTION_VERSION bump, no new event type | yes | yes (Sonnet review, fixes 11cbf07) | partly (its own, the index and the CLI test files run one by one; the 16 CLI failures are identical on `main` 5bc9879; full suite not run; not tried live) | yes (2026-11-12: `main` 11c3685 merged into the branch, then fast-forward) |

## Slice 9: tiers and autonomy levels (integration branch `tiers-base`, 2026-11-21)

Plan `docs/plans/2026-11-20-tiers-and-autonomy.md`, spec `docs/specs/slice-9-tiers-autonomy.md`, proposed rows 163 to 168 in `docs/specs/slice-9-decision-rows.md`, open rulings in `docs/decision-sheet-2026-11-21.md`. Each lane was built on its own branch `tiers/<lane>` and merged into `tiers-base`. "Built" means committed with its tests written; the tests run on GitHub CI, and the integrated branch had a first CI run with three failures fixed in 982ca9cc. All lanes, L15 included, are on `main` (merged with PR #20, 2026-11-23); no lane has been tried live.

| Lane | Content | Built | Reviewed | Merged into `tiers-base` | On main |
|---|---|---|---|---|---|
| L0 | Spec and decision rows D1 to D6 | yes | not verified | yes | yes |
| L1 | Tier and autonomy level at init, status line, level statement in every report | yes (1a58fd89) | not verified | yes | yes |
| L2 | Tier plans, brief templates, skill `rf-brief`, `factory brief` | yes (5a4392ae) | not verified | yes | yes |
| L3 | Autonomy profiles, effective policy, trust ledger, deferred review, agent audit label | yes (8ae9e07d) | not verified | yes | yes |
| L4 | Conductor and runner stages frame, gather, acquire, write; `conductor.*` events | yes (11fbc268) | not verified | yes | yes |
| L5 | Level metrics and benchmark protocol (`factory bench level`) | yes (ecceb8c5) | not verified | yes | yes |
| L6 | Deep tier: skill `rf-deep`, plan pins | yes (1bf6a0c8) | not verified | yes | yes |
| L7 | Hub page `levels`, Learn concepts, overview badges | yes (1fdfc0f5) | not verified | yes | yes |
| L9 | The brief's computed evidence note | yes (0952a780) | not verified | yes | yes |
| L10 | Conductor steps understand, develop (lead, drafter, critic) and maintain | yes (34fe2cf6) | not verified | yes | yes |
| L11 | Validation profile per tier and level | yes (67788a31) | not verified | yes | yes |
| L12 | On-the-fly miner design, skill `rf-miner-suggest`, `check_proposal` (not wired) | yes (b410fdb7) | not verified | yes | yes |
| L13 | Walking-skeleton test of the tiers | yes (b8f423c8) | not verified | yes | yes |
| L14 | Enforcement bundle: PRESS session, tier caps, gate-policy fold reads the level | yes (459595ed, 25df9fc1, e21a613d) | not verified | yes | yes |
| L15 | Make the stock brief plan run end to end | yes (7a8b053c) | not verified | yes | yes |
| R | Stage-alternatives research | prompt only in the repository; reports not verified | no | n/a | n/a |

Known gaps: `AUTONOMOUS_FLOOR` is empty (decision 165 unruled); `check_proposal` is not wired to a tool (IDEA-123); the last screening batch may pass the tier cap (IDEA-124). Follow-ups are IDEA-121 to IDEA-129 in `docs/backlog.md`.

## Before merging this line

State at the restart-and-costs wrap-up (2026-11-12, after the unification on `main` ae5f5b5): items 2, 3 and 4 were done at the unification (backlog reconciled, decisions 118 and 119, `MAP.md` regenerated); item 1 is open (IDEA-65: about 400 test files not run on the unified line); item 5 is open.

1. Run every test file in small batches (never the full suite in one process). The targeted runs of 2026-11-12 fixed 4 product bugs (deadlock in the test harness 6935a07, feed arXiv version e5d7423, false `broken-link` on decision suggestions 6858d22, trace kind order 383aa8e) and about 50 stale tests; files outside this line have not run.
2. Reconcile `docs/backlog.md`: `plan-8-suggest-select` holds ideas 45–59 (aec35cf); this line holds only IDEA-58 among them.
3. Fix decision numbers at merge (117 and 118 are provisional; the reference-layers decision is unnumbered; next free is 120).
4. Regenerate `docs/MAP.md` (`scripts/gen_map.py` is on the `docs-onboarding` line, not on this one).
5. One live trial with the researcher (every feature of this line is untested live: Process now and Process all, the unit cap and time limit, resume, run costs, usage-limit detection): configure the feed on `agentic-science`, add two or three papers from the hub, Process now for screening once, to see the real `claude -p` flags work.

## Slice 10: autopilot (PRs #103 and #104, 2026-12-21/22)

| Branch | Content | Built | Reviewed | Tested | Merged |
|---|---|---|---|---|---|
| `autopilot` (PR #103) | Phase 1: settings events (`autopilot.configured`, `autopilot.digest_recorded`), daily digest, hub Autopilot page with switches, `ops/autopilot/` daily job and systemd units | yes | yes | touched tests locally; CI on the PR | no |
| `autopilot-phase3` (PR #104, on #103) | Weekly summary; phase 2 (budget, screen plan, tier 2 screening); phase 3 (`maintenance` level, `autopilot.item_*`, `maintain-weekly` stage, `autopilot execute`, `autopilot fetch`, hub "This week"); project index 101 | yes | yes, fixes in | touched tests locally; CI on the PR | no |

Every spending step is off by default (`tier2_screening`, `tier3_weekly`, `tier3_execute`); nothing has run against a real model; the plan's supervised live week (T13) is not done.

## Other unmerged branches

`git branch --no-merged main` lists 43 branches (2026-11-11), most from the build of 2026-11-05 to 2026-11-07, landed into the slice 8 line through the `land-*` branches. See `docs/handoff-2026-11-05.md` for that build.

## Slice R: paper review engine (branch `paper-review`, 2026-12-06)

| Branch | Content | Built | Reviewed | Tested | Merged |
|---|---|---|---|---|---|
| `paper-review` | Paper review engine v1 (IDEA-145, plan 2026-12-06-paper-review): `paper_review.*` events, runs, segments, findings with verified spans, synthesis, derived report; six `paperreview_*` tools, `factory paperreview open\|status\|report`, skill `rf-paper-review`, `check` codes `paper-review-open-passes` and `paper-review-finding-orphan`, hub listing with counts only for confidential runs (R-143). Not built: hub page, measurement (R-145), novelty and baseline queries, ingest hidden-text flags (R-144) | yes (mypy and ruff clean on touched files) | no | no (tests written, not run) | no |

