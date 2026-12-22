# Autopilot operations

Shell and systemd glue for the autopilot (spec `docs/specs/slice-10-autopilot.md`). No judgement
lives here; every decision is a `factory` command.

## What runs when

`daily.sh`, 06:30 every day (`Persistent=true`: a run missed while the laptop slept runs at wake-up):

0. `factory autopilot enabled`; if off, log "autopilot off" and stop.
1. `factory autopilot projects` (the active projects). Inactive projects get no tier 1. A failed read
   (exit other than 0 or 2) marks the run failed and skips tier 1; no active projects logs
   "no active projects" and goes to the digest.
2. Per active project: `feed run --project SLUG --due`, `watch run --project SLUG --due` (exit 1 =
   partial; recorded, the run goes on) and `--project SLUG notices check --budget N`.
3. Tier 2 screening, only when the config sets `tier2_screening = true` (default off; turn it on
   after a week of tier 1 has been checked, plan gate). `factory autopilot screen-plan` lists the
   active projects with screening units pending (pass A) and each run's cap (pending units, at most
   the configured per-project screen cap). Before each start, `factory autopilot budget`: exit 3
   (today's spend has reached the daily cap) stops further starts; any other failure also stops
   them and marks the run failed (fails closed). Then `--project SLUG queue process --stage screen
   --cap N --wait`. The runner's watcher runs `queue advance` after each run, which fetches full
   text for the papers added from the feed that screening promoted. The cap is checked between
   runs, not inside one: a run that starts under the cap may end over it, by at most what one
   capped run costs. A run whose log reports no cost (killed before its result line) counts
   $1.00 against the cap, never as free.
3b. Selected plan items, only when the config sets `tier3_execute = true` (default off). Per active
   project, up to 3 times: `autopilot budget` (exit 3 stops all starts; another failure stops and
   marks the run failed), then `--project SLUG autopilot execute --wait`, which carries out the
   first item the researcher ticked in the weekly plan, once (exit 5: nothing pending, next
   project; other non-zero: that project stops, run failed). Human acts are closed as links.
3a. Full-text fetch, per active project, whatever tier 2 does: `--project SLUG autopilot fetch
   --limit 20` fetches, as the system, full text for the promoted works with no document and no
   attempt yet, whatever brought them in (the watch included). No model, no cost.
4. `autopilot digest --record`, then a desktop notification with the top titles.

A step that fails does not stop the others; the script then exits 1. If the switch cannot be
read (any exit other than 0 or 4), nothing runs and the script exits 1: it fails closed. Another
missing `autopilot` subcommand (exit 2) is logged as "not installed yet" and skipped. One `flock` on
`state/run.lock` stops two runs overlapping.

`weekly.sh`, Monday 07:30 (`Persistent=true`), same config, same fail-closed switch. It shares
`state/run.lock` with `daily.sh` but waits for it (up to 3 hours, `AUTOPILOT_LOCK_WAIT`): Monday's
daily digest describes Sunday and must be recorded first. A wait that times out exits 1.
A daily digest describes the day before its cutoff, so the week Monday..Sunday is read from the
digests cut Tuesday..next Monday; spend is read from the run logs of the week.


1. `factory autopilot enabled`; if off, stop.
2. `factory autopilot weekly --week <last week> --out state/weekly/YYYY-Www.md`: the computed weekly
   summary (spec 4.3, interim content), rolled up from the week's recorded daily digests and from
   nothing else, as a Markdown file whose first line is `Subject: ...`.
3. Tier 3, only when the config key `tier3_weekly = true` (default false): per active project
   (`autopilot projects`), `factory --project SLUG digest --record`, then `autopilot budget` (exit 3
   stops further starts; any other failure stops them and fails the run), then
   `queue process --stage maintain-weekly --cap 1 --wait`. The stage reads the recorded digest,
   records one weekly note (`page_record`, kind `weekly-update`) and suggests one maintenance plan
   (`decision_suggest`); it selects and runs nothing. A failed digest skips that project only.
4. A desktop notification, "Factory: weekly summary ready".
5. The delivery hook: only when the config key `weekly_delivery` is `"gmail-draft"`, it runs
   `deliver_gmail_draft.sh FILE`; any other value or none does nothing. The script is a stub for now
   (it logs "gmail delivery not configured yet"); the real one will have a Claude session with the
   Gmail connector create a **draft**, never send a mail.

Evidence goes to `state/heartbeat-weekly.json` and `state/logs/weekly-YYYY-MM-DD.log`. `--dry-run`
prints the commands and writes nothing. **Credentials never enter this repository**: the connector's
access belongs to the Claude session, not to a file here.

## Switches

The on/off switch and the active projects are events, set in the hub (Autopilot page) or with
`factory autopilot on|off`. Nothing here stores them.

## Setup

    cp ops/autopilot/config.example.toml ops/autopilot/config.toml   # edit paths
    ops/autopilot/daily.sh --dry-run                                 # prints commands, runs nothing
    ops/autopilot/install.sh                                         # only after the go
    ops/autopilot/uninstall.sh

`runtime_dir` is the main checkout whose CLI runs (never a working tree). `install.sh` generates
the service unit into `~/.config/systemd/user/` with `ExecStart` set to the absolute path of the
`daily.sh` next to it, `Environment=PATH=` holding the directories of `uv`, `notify-send` and
`flock` found at install time plus `/usr/bin:/bin` (a user unit has no login PATH), and
`DBUS_SESSION_BUS_ADDRESS` for `notify-send`. It refuses to install when `uv` is not found.
`install.sh` handles both jobs (`rf-autopilot-daily` and `rf-autopilot-weekly`, service and timer each);
`install.sh --dry-run` prints all four and writes nothing. The timer is copied as it is;
`systemd/` holds the timer and an example service. Re-run `install.sh` if the tools move;
`uninstall.sh` removes both files and can be run twice. Install from the checkout that should run
daily (after merge).

Before the first `factory autopilot install-defaults`, move the runtime checkout to code that
includes this branch: the factory index version changes from 1 to 2 and older code cannot read
autopilot events.

## Evidence

`state/heartbeat.json` (start, end, per step command, exit status, duration; written atomically),
`state/logs/YYYY-MM-DD.log`. Both are git-ignored and are evidence, not state.

## Tests

    uv run --project platform pytest ops/autopilot/tests -q
