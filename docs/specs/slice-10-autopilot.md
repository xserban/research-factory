# Slice 10: autopilot — scheduled daily intake and weekly update plans

**Status:** proposed, 2026-12-21 (researcher's direction of the same day). Rulings R1 to R8 made on 2026-12-21 (section 9); decision rows 173 to 175 proposed. Builds on [00-system.md](00-system.md), [01-rigour.md](01-rigour.md), [slice-4b-living-corpus.md](slice-4b-living-corpus.md) (watch, digest, decision 63), [slice-4c-feed.md](slice-4c-feed.md) and the factory feed (decision 169), [slice-8-develop.md](slice-8-develop.md) (suggest and select), [slice-9-tiers-autonomy.md](slice-9-tiers-autonomy.md) (runner, conductor, deferred review). Backlog: IDEA-02, IDEA-58, IDEA-126, IDEA-129.

Verification mark: statements about existing code carry a path (under `platform/src/factory/`) read on 2026-12-21 on main at `c9c48974`. **[unverified]** marks a claim not re-read in code.

## 1. Problem and goal

Every step the factory automates today starts when the researcher opens a session or presses a button. The researcher wants the factory to run as a service across the active projects (section 4.7):

1. **Daily:** fetch and rank new papers for each project; re-run each project's watch; screen what entered the candidate pool; fetch full text for includes.
2. **Daily digest:** the top 5 new papers across the factory, and one line of counts per active project.
3. **Weekly:** a literature update per project (what is new, which conclusions changed, which notices touch the corpus) and a proposed **update plan** that the researcher approves option by option.
4. **After approval:** run the approved options without further prompting, up to the budget.

5. **Control from the hub:** one switch that turns the whole autopilot on or off, and one switch per project.

Non-goals: a daemon or scheduler inside `platform/` (decision 63 stands); any change to which gates an agent may close (slice 9 governs that, unchanged); automatic training of the feed ranker (factory-feed ruling 4 stands); delivery by mail or chat from the platform; hosting on a server (slice 5; later).

## 2. Binding constraints

- **Decision 63 (no scheduler in the platform).** The platform offers due-aware, idempotent commands and computes everything from events. All scheduling, sequencing across projects and delivery live in `ops/autopilot/`, outside `platform/`. Platform additions in this slice are commands and services that a scheduler calls, never timers.
- **Decision 6 (the platform never calls a model).** Judgement steps are `claude -p` processes started by `services/runner.py` (`build_command`, `runner.py:1021`), each its own MCP session with a tool allow-list.
- **Human acts stay human.** Agents suggest; only a human selects (`services/decisions.py`, module docstring). Selection of a plan option is a human act through the hub or CLI. Screening disagreements, audits, notice assessments, protocol amendments and snowball selections (decision 158) stay in the human queue (`services/human_queue.py:42`).
- **Provenance.** Every agent run records model, skill version and `input_blob` (runner invariants); the autopilot adds no unrecorded agent work.

## 3. What exists (survey, 2026-12-21)

| Need | Existing | Path |
|---|---|---|
| Daily paper feed, per project and factory-wide | `feed_run`, `feed_run_all`, shared category cache, SPECTER2 project scores, general like/dislike ranker | `services/feed.py`, `services/factory_feed.py`, `services/feed_ranker.py` |
| Re-run recorded searches, dedup, route to screening | `factory watch run --due --all`, exit codes 0/1/2, per-project lock | `services/watch.py`; slice 4b ruling 5 |
| Retractions, new versions, conclusion diffs | notices, versions, conclusions | `services/notices.py`, `services/versions.py`, `services/conclusions.py` |
| Weekly summary as computed facts | `digest_build`, `record_digest`, `last_digest_cutoff`, agent view | `services/digest.py:107-209` |
| Screening, extraction, miners as capped agent runs | pipeline over stages with pending units, one pipeline per project | `services/pipeline.py`, `services/runner.py` |
| Gate-aware multi-step runs | conductor; stage `maintain` exists in the runner (skill `rf-living`), but the conductor closes no gate there and covers no verifier or auditor role (IDEA-126) | `services/conductor.py:74,101`; `tiers/plans.py:36` |
| Cost per run | `run_cost`, `cost_report` from the run log's `total_cost_usd` (API-equivalent price) | `services/run_costs.py` |
| Proposals the researcher approves | `decision.suggested` / `decision.selected`; levels `goal … protocol` | `model/decisions.py:46-53`, `services/decisions.py:135,193` |
| Pages in the hub | `page.recorded` | `services/pages.py:338` |
| Human queue | gates incl. deferred review | `services/human_queue.py:42-132` |

Not built: any scheduled caller; a decision level for maintenance; a mapping from a selected option to a run; a cross-project weekly view; a cost cap across runs and projects.

## 4. Design

Three tiers of work, run by two scheduled jobs. Each tier works without the next one, so they can be switched on in order.

### 4.1 Tier 1: mechanical intake (daily, no model)

`ops/autopilot/daily.sh`, run by a systemd user timer (section 6):

1. `factory autopilot projects` first, then for each active project SLUG (inactive projects get no tier 1, section 4.7; no `--all` is used):
2. `factory feed run --project SLUG --due` and `factory watch run --project SLUG --due`
3. `factory --project SLUG notices check --budget N` (`cli/main.py:4769`; its `--all` means every corpus work, not every project, so the script loops)
4. `factory autopilot digest --record` (section 4.6), then the desktop notification;
5. write a heartbeat (`ops/autopilot/state/heartbeat.json`: start, end, exit status per command).

No agent runs in tier 1. Its cost is network calls only. A failure in one project is reported and does not stop the others (exit status 1 of `watch run`).

### 4.2 Tier 2: judgement on intake (daily, budgeted)

After tier 1, for each active project with pending units, the script starts **one pipeline restricted to the stages the researcher allowed** (ruling R2: `screen` and the automatic acquisition steps). Existing command: `factory --project SLUG queue process --stage screen --cap N --wait` (`cli/queue.py:83`); one screening run per project per day, the cap `screen_cap_per_project` of the latest `autopilot.configured`.

- Screening here is pass A and pass B as the protocol defines them; they are agent passes already. No gate moves: disagreements and audits go to the human queue as today.
- Full-text fetch for includes is a deterministic step (`work_queue.advance`, runner invariants) and needs no model.
- Extraction, miners, snowballing and protocol changes do **not** run in tier 2; they wait for the weekly plan (ruling R2).

Before each start the script asks `factory autopilot budget` (new, section 5.2) and stops starting runs once the day's cap is reached.

### 4.3 Tier 3: weekly update and plan (weekly, budgeted)

`ops/autopilot/weekly.sh`, Monday morning, after the daily job:

1. `factory digest --all --since last --record` writes `digest.generated` per project (computed facts).
2. For each enrolled project, one runner stage `maintain-weekly` (new spec over the existing `maintain` stage, skill `rf-living` extended): the agent reads `digest_get`, the human queue counts, the feed's top items and the conclusion diffs, and records:
   - **a weekly note** through `page_record` (kind `weekly-update`): new works by route with the query that found them, conclusion changes, notices, what is waiting for the researcher. Every number in it is quoted from the digest; the note adds prose and priority, not counts.
   - **an update plan** through `decision_suggest` at the new level `maintenance` (section 5.1), one item per proposed action, each with grounds (event or work ids). Earlier open plans of the project are superseded (`supersedes`).
3. `ops/autopilot/notify.sh` (ruling R5) sends a desktop notification; the weekly agent session also creates a Gmail draft to the researcher with the notes (connector access is the session's, never the platform's).

Interim content (ruling of 2026-12-21): until the agent-written weekly note exists (a later phase), `weekly.sh` produces and delivers a computed weekly summary instead. `factory autopilot weekly` rolls the week (ISO week, local time) up from the recorded `autopilot.digest_recorded` blobs of that week and from nothing else: the days covered and missing, the top papers of the week (deduplicated, at most 10), per active project the summed counts with `waiting` from the last digest, and the spend (the last digest of each day). It is rendered as Markdown with a `Subject:` line, written to `state/weekly/YYYY-Www.md`, announced by a desktop notification, and, when the config key `weekly_delivery` is `gmail-draft`, handed to a delivery hook that creates a Gmail draft, never a sent mail. No model is called, and credentials never enter the repository.

### 4.4 Approval and execution

The researcher selects items on the hub (or `factory decision select`). On the next daily run, the script calls `factory autopilot execute --project SLUG` (new, section 5.3). It reads the accepted selections of open maintenance decisions and starts the matching runs, within the budget. Each executed item is recorded (`autopilot.item_started`, `autopilot.item_finished`, system actor) so a selection is run once, never twice. Items that are human acts (amend protocol, assess a notice, select a snowball round) are not executed: they link to the queue entry or hub page where the researcher does them.

### 4.5 The weekly view

The hub's Autopilot page (section 4.7) gains a "This week" section (`site serve --all`) lists per project: the weekly note, the open update plan with tick boxes (the select act), human-queue counts, runs and cost of the week, and the heartbeat state. It is a reader over events, built like the other hub payloads.

### 4.6 Daily digest (no model)

Built after tier 1 and again after tier 2, by a pure builder `autopilot.daily_digest(settings, day)`:

- **Top 5 papers:** the first five cards of `factory_feed.today()` (`services/factory_feed.py:484`) first fetched since the previous digest, each with title, link, the general ranker's score and its project badges (the projects whose core works it resembles, at the badge line of the factory feed). Before the general ranker is first trained, Today is newest first (factory-feed assumption A3); the digest then says "ordered by date: the ranker is not trained yet". Papers the researcher has already reacted to are skipped.
- **Per active project, one line:** new candidates from watch cycles, records screened by the day's agent runs, new includes, full texts fetched, items waiting in the human queue, and failed runs. All are counted from events.
- **Cost line:** the agent spend of the day against the cap (section 5.2).

The digest contains no prose written by an agent, so it costs nothing and can be checked against the events. `--record` writes `autopilot.digest_recorded` (cut-off, blob hash of the rendered Markdown and JSON, counts) in the factory scope, so "since the previous digest" is computed. Delivery (ruling R9): a desktop notification with the five titles, and the hub's Autopilot page. The daily digest is not emailed; the weekly Gmail draft (R5) links to that week's digests.

### 4.7 Control: on, off and active projects

The autopilot's settings are recorded as events in the factory scope (decision 169, `<root>/factory/`), not in a file, so every change can be traced and the hub can show who changed what and when:

- `autopilot.configured` (human actor only): `enabled` (bool), `projects` (the active project slugs), `daily_cap_usd`, `screen_cap_per_project`. Each event supersedes the previous one; the fold keeps the latest.
- The hub's **Autopilot** page (`site serve --all`) shows the master switch, one switch per project, the cap, the last heartbeat, today's digest and, from phase 3 on, the weekly notes and plans. A switch posts to `/api/autopilot/configure` with the hub token (the factory feed's hub acts work the same way, `services/site_hub_feed.py:15-17`). CLI equivalent: `factory autopilot on|off`, `factory autopilot projects --set SLUG...`.
- **Effect of off.** The systemd timers keep firing. The scripts begin with `factory autopilot enabled`, which exits 4 when the master switch is off, and then do nothing; an inactive project is skipped at every tier. A run already going when the switch turns off finishes, and no new run starts. The hub never touches systemd. Whether the timers are installed is shown on the page from the heartbeat; it is not a switch.
- **Which projects are offered.** All projects under the root, except projects in paper-review mode that hold confidential manuscripts (slice R), which are not listed. A new project starts inactive. The first `autopilot.configured` is written at install with ruling R6's two projects active and the master switch off.
- `ops/autopilot/config.toml` keeps only what belongs to the machine: the runtime checkout path, the project root and the notification command.

## 5. Platform additions

### 5.1 Decision level `maintenance`

`DecisionLevel.MAINTENANCE` (`model/decisions.py:46`). A maintenance item carries an action kind in a closed list so execution is mechanical:

| Action kind | Executed as | Human act? |
|---|---|---|
| `screen-backlog` | pipeline stage `screen` | no |
| `extract-new` | pipeline stage `extract` | no |
| `mine:<miner id>` | runner stage `mine:<id>` | no |
| `references-new` | `references_extract` (deterministic) and reference layering run | no |
| `feed-send` (work ids) | `feed.sent` to the link inbox | yes: the selection is the send |
| `snowball-round` | opens the round for the researcher's selection (decision 158) | yes |
| `protocol-amend` | links to the amendment; never applied by the agent | yes |
| `notice-assess` | links to the notice queue | yes |
| `watch-full-replay` | `watch run --project SLUG --full` | no |

The subject is technical (`setting`), so an item may be `recommended` (`model/decisions.py:39`). Representation of the action kind (a field on `DecisionItem` or a prefix in `item_id`) is for the design note of plan task T2; a new event field needs a design note (00-system).

### 5.2 Budget read: `factory autopilot budget`

Computed from `run_costs.all_run_costs` across active projects: the sum of `cost_usd` of runs started since 00:00 local time, against `daily_cap_usd` of the latest `autopilot.configured` (section 4.7). Prints `remaining`, exits 3 when nothing remains. The cap is a factory-scope setting, not a project budget (`services/budgets.py` binds users and projects). Caveat carried from `run_costs`: the figure is the API-equivalent price the CLI reports, which matches what is drawn from API credit (ruling R1).

### 5.3 `factory autopilot execute`

A service `services/autopilot.py`: `pending_items(project)` (accepted selections of maintenance decisions without `autopilot.item_finished`), `execute_next(project, budget)` (starts one run for the first executable item, records `autopilot.item_started`; the runner's watcher records `autopilot.item_finished` with the run outcome). Pure reads apart from those two events. Refuses, with nothing written, when a pipeline or run holds the project.

### 5.4 Runner stage `maintain-weekly`

A `StageSpec` (`runner.py:122`) with allow-list `digest_get`, `human_queue`-read tools, `feed_list`, `conclusion_status`, `notice_list`, `page_record`, `decision_suggest`, `decision_list`; model Sonnet; one unit per run (one project-week). The unit is pending when a `digest.generated` exists with no `page.recorded` of kind `weekly-update` after it. Held-out handling: `digest_get` already returns the agent view (decision 43); the note and plan therefore carry no held-out information.

## 6. Operations (outside `platform/`)

- `ops/autopilot/config.toml`: runtime checkout path, project root, notification command. Switches, active projects and caps are events (section 4.7).
- `ops/autopilot/{daily,weekly,notify}.sh`: run the commands of section 4 with `--project-root` set to the pilot data root and the CLI of the **runtime checkout** (memory: never the working tree), under one `flock` so two runs never overlap.
- `~/.config/systemd/user/rf-autopilot-{daily,weekly}.{service,timer}`: `OnCalendar=*-*-* 06:30` and `Mon *-*-* 07:30`, `Persistent=true` so a run missed while the laptop slept runs at wake-up.
- `ops/autopilot/state/`: heartbeat and a per-day log; evidence, not state (the events are the record).
- A `factory autopilot status` read (runs of the day, cost, last heartbeat, open plans) for the hub and the terminal.

## 7. Rigour

- R-05: counts, costs and due times are computed from events and run logs, never typed by an agent.
- R-20: the weekly agent sees only the agent view of the digest; held-out works are read as corpus (decision 37.9) and never marked.
- Every weekly note and plan carries the level statement of slice 9 (section 8) when the project has one, and states the week's agent runs and their outcome.
- A plan item executes only after a human selection; an execution is recorded once; a failed run is reported, not retried silently.

## 8. Rollout

1. Week 1: tier 1 only on the active projects; check digests and heartbeats.
2. Week 2: tier 2 on `agentic-science` with a small cap; compare screening against the researcher's spot checks.
3. Week 3: tier 3 and execution on `agentic-science`; then the other active projects.

IDEA-129 (a live end-to-end run) is met by step 3.

## 9. Rulings

Made by the researcher on 2026-12-21:

- **R1 Billing.** Agent runs draw on the researcher's $200 monthly API credit on the Claude account; a hard daily cap of $5 (about $150 a month) stops new runs (section 5.2).
- **R2 Daily autonomy.** Without an approved plan the daily job screens new candidates and fetches full text; extraction, miners and everything else wait for the weekly plan.
- **R3 Host.** This laptop, systemd user timers.
- **R4 Next step.** Spec and plan before code.
- **R5 Notification.** A desktop notification, the hub "This week" page, and an email draft of the weekly notes to the researcher through the Gmail connector. The draft is made by the scheduled agent session outside the platform; the platform sends nothing.
- **R6 Enrolment.** `agentic-science` and `chest-ct-vlm`; the `la-brief*` and `referee-cain27` projects are left out.
- **R7 Feed items into screening.** The feed stays a reading list; the weekly plan may propose `feed-send` items, and the researcher's selection sends them.
- **R9 Daily digest.** Added 2026-12-21: the top 5 papers of the day and one line of counts per active project, made without a model; desktop notification and hub page (section 4.6).
- **R10 Control.** Added 2026-12-21: an on/off switch for the whole autopilot and one per project, on the hub, recorded as factory-scope events (section 4.7).
- **R8 Decision level.** A new level `maintenance` (decision row 174), adopted on Claude's recommendation; `plan` is not reused, because its binding rules serve the study plan.

## 10. Proposed decision rows

| No. | Decision | Status |
|---|---|---|
| 173 | Scheduled operation lives in `ops/autopilot/` with platform commands for budget, status and execution of selected maintenance items; decision 63 unchanged | Proposed |
| 174 | Decision level `maintenance` with a closed list of action kinds; execution only after a human selection, recorded once (`autopilot.item_started`, `autopilot.item_finished`) | Proposed |
| 175 | The daily agent cap is a factory-scope setting (`autopilot.configured`); spend is computed from run logs; it is not a project budget | Proposed |
| 176 | Extend the factory-scope allow-list of decision 169 with `autopilot.configured` (human only) and `autopilot.digest_recorded` (system) | Proposed |
