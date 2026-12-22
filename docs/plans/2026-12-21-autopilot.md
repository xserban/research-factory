# Autopilot: scheduled daily intake and weekly update plans (plan, 2026-12-21)

Status: phase 1 (T0–T3b) built, reviewed, review fixes in, on branch `autopilot` (PR #103, not merged); weekly summary on `autopilot-weekly`; phase 2 (T4, T5) built on `autopilot-phase2`, tier 2 off by default (`tier2_screening`); phase 3 in progress. Spec: [slice-10-autopilot.md](../specs/slice-10-autopilot.md). Rulings R1 to R8 made 2026-12-21 (spec section 9): $5 daily cap, `agentic-science` and `chest-ct-vlm` active at install; added 2026-12-21: daily top-5 digest (R9) and hub on/off and project switches (R10), feed sends only through the weekly plan, desktop notification plus a Gmail draft. Branch: `autopilot`, one worktree, off main.

## 1. Goal

Run the factory as a service on the researcher's laptop: tier 1 (feed, watch, notices; no model) and tier 2 (screening with fetch; budgeted) every morning, tier 3 (weekly note and update plan per project) every Monday, and execution of the plan items the researcher selects. Delivered in the rollout order of spec section 8, each phase usable alone.

## 2. Phases and tasks

TDD for every task under `platform/`; `ops/` scripts are tested with a dry-run mode against a fixture root. Model tiers per memory `sdd-review-tiers` and `subagents-never-opus`: builders Sonnet at most.

### Phase 1: tier 1, no model (target: running by 2026-12-23)

- **T0 Settings events.** Design note, then `autopilot.configured` and `autopilot.digest_recorded` added to `FACTORY_EVENT_TYPES` (`model/factory_scope.py`), the fold, `factory autopilot on|off|projects|enabled`, a refusal test for a non-human actor, and the install-time first event (master off, R6 projects active). Decision rows 175 and 176. Agent: rf-builder-critical (events and folds).
- **T1 Ops skeleton.** `ops/autopilot/config.toml` (runtime path, project root, notification command), a first step that exits when `autopilot enabled` says off and that loops over the active projects only, `daily.sh` with `--dry-run`, global `flock`, heartbeat JSON, per-day log. Calls `feed run --all --due`, `watch run --all --due`, and `notices check --budget N` per active project. Exit status: worst of the commands. Agent: rf-builder.
- **T2 systemd units.** `ops/autopilot/systemd/rf-autopilot-daily.{service,timer}` (06:30, `Persistent=true`), an `install.sh` that links them into `~/.config/systemd/user/` and an `uninstall.sh`. Installed only after the researcher's go. Agent: rf-builder.
- **T3 `factory autopilot status`.** Service `services/autopilot.py` read: last heartbeat, cycles and feed fetches of the day per active project, failures. CLI and MCP read tool. Agent: rf-builder.
- **T3a Daily digest.** `autopilot.daily_digest` builder: top 5 from `factory_feed.today()` that are new since the last digest and have no reaction, with score and badges; the date-ordered fallback before training; one count line per active project; cost line. `factory autopilot digest [--record]`, Markdown and JSON, `notify-send` with the five titles from `daily.sh`. Tests on a fixture factory feed. Agent: rf-builder.
- **T3b Hub Autopilot page.** Cross-project page on `site serve --all` (IDEA-97 design system, laptop widths): master switch, project switches (paper-review projects not listed), cap, heartbeat and timer state, today's digest. `/api/autopilot/configure` with the hub token writes `autopilot.configured`. Click tests for the switches. Agent: rf-builder.

Gate: one week of heartbeats and digests checked by the researcher.

### Phase 2: tier 2, screening (target: week of 2026-12-28)

- **T4 Budget read.** `factory autopilot budget`: today's summed `cost_usd` across active projects from `run_costs.all_run_costs`, cap from the latest `autopilot.configured`, exit 3 when spent. Tests: runs before midnight excluded, unpriced runs counted as 0 and listed, cap reached exactly. Agent: rf-builder.
- **T5 Daily tier 2 in `daily.sh`.** For each active project with pending screening units: budget check, then `queue process --stage screen --cap N --wait`; after the run, `queue process` automatic steps for fetch [verify in task: `work_queue.advance` runs on the watcher; no extra call needed]. Agent: rf-builder.
- **T6 Review.** rf-reviewer on phases 1 and 2.

Gate: researcher spot-checks a sample of the agent's screening on `agentic-science`.

### Phase 3: tier 3, weekly note and plan (target: January 2027)

- **T7 Design note + decision level.** Design note for `DecisionLevel.MAINTENANCE` and the action-kind field (spec 5.1), the two `autopilot.item_*` events (spec 5.3). Decision rows 173 to 175 added to `docs/decisions.md` as Proposed. Agent: rf-builder-critical (events and folds).
- **T8 Model and fold.** Level, action kinds, events, projection; refusal tests (unknown kind, human-only kind recorded as executable, selection by an agent). Agent: rf-builder-critical.
- **T9 Runner stage `maintain-weekly`.** `StageSpec`, allow-list (spec 5.4), pending-unit rule, prompt; skill `rf-living` gains the weekly-note and plan section. Test that the allow-list holds no gate act and no Bash. Agent: rf-builder-critical (provenance).
- **T10 `weekly.sh` + timer.** `digest --all --since last --record`, then one `maintain-weekly` run per active project within the budget, then `notify.sh` (R5: `notify-send`). The Gmail draft is made by a separate scheduled Claude Code session (not the runner: the runner's allow-list holds only factory tools); verify that a headless session can use the Gmail connector, else fall back to a Markdown file in `ops/autopilot/state/`. Agent: rf-builder.
- **T11 `factory autopilot execute`.** `pending_items`, `execute_next`, item events, once-only guarantee under concurrent calls (lock test), human-only kinds returned as links. Called from `daily.sh` after tier 2. Agent: rf-builder-critical.
- **T12 Hub "This week".** A section of the Autopilot page (T3b) (design system of IDEA-97; laptop widths, decision 172): weekly notes, plan with tick boxes posting the select act, queue counts, runs and cost, heartbeat. Click tests. Agent: rf-builder.
- **T13 Review and live week.** rf-reviewer; one supervised live week on `agentic-science` (IDEA-129); MAP regenerated; backlog and build-status updated.

## 3. Risks

- **Laptop asleep.** `Persistent=true` catches up at wake-up; a missed day is reported by the heartbeat, never doubled (watch and feed are due-aware).
- **Runtime drift.** Scripts call the runtime checkout named in the config; the projection version moves with merges (memory `cli-on-runtime-not-main`). T3 reports a version mismatch.
- **Cost estimate.** `cost_usd` is the CLI's API-equivalent figure; verify after week 2 that it matches the credit drawn (R1).
- **Agent screening drift.** Spot checks at the phase 2 gate; disagreements and audits stay human as today.

## 4. Out of scope

Server hosting (slice 5); training the feed ranker automatically; any gate an agent may not close today; mail sent by the platform.
