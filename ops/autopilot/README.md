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
3. Tier 2 screening: placeholder, not built yet.
4. `autopilot digest --record`, then a desktop notification with the top titles.

A step that fails does not stop the others; the script then exits 1. If the switch cannot be
read (any exit other than 0 or 4), nothing runs and the script exits 1: it fails closed. Another
missing `autopilot` subcommand (exit 2) is logged as "not installed yet" and skipped. One `flock` on
`state/run.lock` stops two runs overlapping.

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
`install.sh --dry-run` prints the unit and writes nothing. The timer is copied as it is;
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
