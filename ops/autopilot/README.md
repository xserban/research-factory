# Autopilot operations

Shell and systemd glue for the autopilot (spec `docs/specs/slice-10-autopilot.md`). No judgement
lives here; every decision is a `factory` command.

## What runs when

`daily.sh`, 06:30 every day (`Persistent=true`: a run missed while the laptop slept runs at wake-up):

0. `factory autopilot enabled`; if off, log "autopilot off" and stop.
1. `feed run --all --due`.
2. `watch run --all --due` (exit 1 = some project partial; recorded, the run goes on).
3. `notices check --budget N` for each project of `factory autopilot projects`.
4. Tier 2 screening: placeholder, not built yet.
5. `autopilot digest --record`, then a desktop notification with the top titles.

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

`runtime_dir` is the main checkout whose CLI runs (never a working tree); the units point at
`~/Documents/Projects/research-factory/ops/autopilot/daily.sh`, so install after merge.

## Evidence

`state/heartbeat.json` (start, end, per step command, exit status, duration; written atomically),
`state/logs/YYYY-MM-DD.log`. Both are git-ignored and are evidence, not state.

## Tests

    uv run --project platform pytest ops/autopilot/tests -q
