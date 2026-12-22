# Design note: the `maintenance` decision level and the autopilot item events

Date: 2026-12-22. Status: built (tasks T7 and T8 of `docs/plans/2026-12-21-autopilot.md`); decisions 173 and 174 proposed. Spec: `docs/specs/slice-10-autopilot.md` sections 4.4, 5.1, 5.3.

## 1. The level and the action kind

`DecisionLevel.MAINTENANCE = "maintenance"`. The agent suggests upkeep (screen the backlog, extract new works, run a miner) and the researcher selects. The subject is technical (`setting`), so `recommended` is allowed; the selection rules are unchanged: only an agent suggests, only a human selects over an unforged channel, and an agent's selection is refused by the service and ignored by the fold.

**Representation.** `DecisionItem` gains two optional fields with defaults, so every older `decision.suggested` event stays valid and folds to the same rows:

- `action`: one of `screen-backlog`, `extract-new`, `references-new`, `feed-send`, `snowball-round`, `protocol-amend`, `notice-assess`, `watch-full-replay`, or `mine:<miner id>` (the id a slug). A field was chosen over an `item_id` prefix because item ids are `I01`, `I02`, ... throughout the decision code and the hub.
- `targets`: feed entry ids (the arXiv ids used as `entry_id` by `feed.send`), for `feed-send` only.

Validator: at level `maintenance` every item has an `action`; at any other level no item has `action` or `targets`; `targets` is non-empty if and only if the action is `feed-send`.

## 2. Action classes (`model/maintenance.py`)

`action_class(action)` returns `run` (`screen-backlog`, `extract-new`, `mine:*`: start the runner stage `screen`, `extract`, `mine:<id>`), `deterministic` (`references-new`: a platform step, no model) or `link` (`feed-send`, `snowball-round`, `protocol-amend`, `notice-assess`, `watch-full-replay`: human acts; `watch_run` refuses a full replay to any actor but a human). The autopilot never executes a `link` item. For `feed-send` the selection is the send: the hub performs it as the human in the same request (task T12); the autopilot only closes the item as `linked`.

## 3. Two project-scope events

Both are written by the system actor only (not factory scope: they belong to one project's decisions).

- `autopilot.item_started`: `decision_id`, `item_id`, `action`, `selection_event_id` (the human selection that licensed it), `run_id` (or null).
- `autopilot.item_finished`: `decision_id`, `item_id`, `outcome` (`complete`, `failed`, `linked`, `skipped`), `run_id` (or null), `detail` (at most 300 characters).

**Owner.** The `decisions` module owns both events and the table `autopilot_items`: the events only make sense against a decision, and the `autopilot` module of the registry owns factory-scope events with no tables.

## 4. Projection

Table `autopilot_items`, one row per (decision, item): action, started event and time, run id, finished event, time, outcome and detail. `decision_items` gains the columns `action` and `targets`. Project projection version 100 to 101 (a rebuild on first open; a runtime move at deploy).

Folds are total and atomic. A start folds only for an item of a live (not superseded) maintenance decision that the accepted selection validated, with the item's own action, naming the decision's accepted selection event, not a `link` kind, and not already started. A finish folds once: after a start, or with outcome `linked` for a `link` item never started. Anything else changes nothing, on rebuild too.

## 5. Service (`services/autopilot_items.py`)

`record_item_started`, `record_item_finished`, `item_state`, `pending_items`. Refusals, with nothing written: unknown decision or item; not a maintenance decision; item not selected by a human; a `link` kind started; `linked` for a non-`link` kind; a finish without a start (except `linked`); a second start or finish. The check and the write run under the project write lock, so two concurrent callers cannot both start an item. `pending_items` lists selected items of non-superseded maintenance decisions without a finish. Running the item (`execute_next`) is task T11.

## 6. Compatibility

Older logs hold no `action`, `targets` or item events; they fold unchanged. A rebuild of a log with the new events under older code is not supported (the older catalog does not know them).

## 7. The weekly note (task T9)

`page.recorded` gains kind `weekly-update`. Its scope is the project-week, `week:YYYY-Www` (ISO week, `WEEK_SCOPE_RE`), added to `SCOPE_RE`; the project is implicit because the event is project-scope. Older events (kind `synthesis`) validate unchanged. `record_page` derives the kind from the scope.

The mechanical check differs: a weekly page is checked against the project's latest recorded digest (`weekly_context`), not the corpus. Every number must occur in the digest's Markdown rendering (agent view) or in the scope; a citation or quotation cannot be verified there, so any fails the check. The fingerprint is the digest id, so the page is stale once a later digest is recorded. A week page is refused when no digest is recorded.

`list_pages` returns syntheses only by default, so the hub and site readers (which look the scope up in the corpus) are unaffected; `kinds=("weekly-update",)` lists the notes. `digest_get` takes `since="recorded"`: the latest recorded digest as stored (a plain `last` is empty after the weekly job recorded it). The runner stage `maintain-weekly` (skill `rf-living`) is pending (`weekly_update_pending`) when the latest `digest.generated` has no weekly-update page recorded after it.
## 8. Executing selected items (task T11)

`services/autopilot_execute.py`: `execute_next(project, unit_cap)` reconciles, refuses (nothing written) while a run or pipeline holds the project, then carries out the first pending item (decision order, then item id), once. `run` kinds start the runner stage and record the start with the run id; a refused start is recorded as a start without a run and a finish `skipped` with the reason. `references-new` runs `extract_references` as the system actor (as the pipeline's automatic steps already do), capped at the unit cap, and records `complete`, `failed` or `skipped`. `link` kinds (`watch-full-replay` among them) are closed `linked` and return the hub link; every pending link item is closed in the call that finds it, before the next executable item, so human acts never use up one of the daily script's three calls. `factory --project SLUG autopilot execute [--wait] [--json]` (active projects only; permission `cli:autopilot execute` = work:run) exits 0 when something happened, 5 when nothing is pending, 2 on refusal. `daily.sh` calls it after screening when `tier3_execute = true`.

**No change to the runner's watcher.** Spec 5.3 has the watcher record the finish of a run's item. Instead `reconcile` closes each started item whose run has ended (`complete`, or `failed` for a failed or lost run), at the start of every `execute_next`. The finish is therefore recorded at the next call, not at the run's end; a started item with no run id is left alone.

## 9. Review fixes (2026-12-22)

- A start refused for a reason other than "no pending unit for the stage" (the `claude`
  executable missing, a failed launch, a failed calibration, a run or pipeline opened meanwhile)
  writes nothing: the item stays pending and the next call retries. Only a `stage` refusal closes
  the item as `skipped`.
- Before starting a run item, `execute_next` adopts a run of the same stage started after the
  selection that no item start records (a crash between `start_run` and the item start), so an
  item never gets a second run. A run the researcher started by hand in that window is adopted
  too: it is the same work.
- `reconcile` reads every started, unfinished item with a run, whatever its decision's state;
  `record_item_finished` closes a started item even when its decision was superseded or
  re-selected since.
- `decision_suggest` refuses to supersede a maintenance decision the researcher has selected
  (it would cancel ticks still to be carried out).
- `factory autopilot execute` reads the budget itself and exits 3 when the cap is reached.
- Open: a run ended on the usage limit is closed `complete`; resuming it is the researcher's.
  Hub counters that count `page.recorded` now include weekly notes.
