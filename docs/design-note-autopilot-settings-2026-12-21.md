# Design note: the autopilot's settings as factory-scope events

Date: 2026-12-21. Status: built (task T0 of `docs/plans/2026-12-21-autopilot.md`); decisions 175 and 176 proposed.

## 1. Two event types

**`autopilot.configured`** (human actor only). Payload: `enabled` (bool); `projects` (project slugs, sorted, unique, each matching the slug pattern); `daily_cap_usd` (0 < x <= 100); `screen_cap_per_project` (1 to `MAX_UNIT_CAP` of `services/runner.py`, currently 200). Each event is the whole setting, not a patch, so the latest one wins and no event depends on an earlier one.

**`autopilot.digest_recorded`** (system actor). Payload: `cutoff` (ISO time up to which the digest looked), `blob` (hash of the rendered digest), `counts` (name to integer). Only the type, model, catalog entry and fold are built here; the digest builder is a later task (spec 4.6).

## 2. Fold

The factory projection (`index/factory_scope.py`, version bumped 1 to 2) gains two tables. `factory_autopilot` holds one row, the latest valid `autopilot.configured` from a human actor. `factory_autopilot_digests` holds one row per valid `autopilot.digest_recorded` from a system actor. Both handlers are total: a malformed payload or a wrong actor kind changes nothing, on rebuild too.

## 3. Why the factory scope

The switch, the cap and the active projects belong to the researcher's machine and attention, not to a project. The factory scope (decision 169) already holds acts of that kind, on the same writer, index and catalog, with an allow-list. Events give every change an actor and a time, which the hub's Autopilot page shows; a settings file would not.

## 4. Service and boundary

`services/autopilot_settings.py`: `current` (defaults when no event: off, no project, $5.00, 20), `configure` (merges over the current setting, validates, writes one event), `eligible_projects`, `install_defaults`. A non-human actor is refused before the scope is opened, so nothing is written. A project must exist under the root and be eligible.

**Eligibility.** Slice R records confidentiality per run (`paper_review.opened.confidential`), not as a project mark. A project is therefore excluded as a whole when it holds any confidential paper-review run.

## 5. CLI

`factory autopilot show | on | off | enabled | projects [--set|--add|--remove SLUG...] | cap --usd X --screen N | install-defaults`. `enabled` prints `on` and exits 0, or prints `off` and exits 4; scheduled scripts rely on it. The CLI parses and formats; the service holds the logic.
