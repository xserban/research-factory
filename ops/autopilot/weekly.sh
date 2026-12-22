#!/usr/bin/env bash
# Autopilot weekly run: the computed weekly summary as a Markdown file, tier 3 (the agent-written
# weekly note and plan, when the config says so), a notification and the optional delivery hook. See README.md.
# Usage: weekly.sh [--dry-run]   (env AUTOPILOT_WEEK=YYYY-Www summarises that week)
# Exit: 0 all steps ok (or off), 1 some step failed or the lock wait timed out.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG="${AUTOPILOT_CONFIG:-$HERE/config.toml}"
STATE="${AUTOPILOT_STATE_DIR:-$HERE/state}"
export AUTOPILOT_STATE_DIR="$STATE"
DRY=0
[[ "${1:-}" == "--dry-run" ]] && DRY=1

eval "$(python3 -I "$HERE/load_config.py" "$CONFIG")"
export FACTORY_ROOT="$PROJECT_ROOT"

if [[ -n "$CLI_COMMAND" ]]; then
    read -r -a CLI <<<"$CLI_COMMAND"
else
    CLI=(uv run --project "$RUNTIME_DIR/platform" factory)
fi
read -r -a NOTIFY <<<"$NOTIFY_COMMAND"
DELIVER="${AUTOPILOT_DELIVER_SCRIPT:-$HERE/deliver_gmail_draft.sh}"
# The week that ended before this one (today minus 7 days is always in it).
WEEK="${AUTOPILOT_WEEK:-$(date -d "7 days ago" +%G-W%V)}"

if ((DRY)); then
    LOG=/dev/stderr
    STEPS=/dev/null
else
    mkdir -p "$STATE/logs"
    LOG="$STATE/logs/weekly-$(date +%F).log"
    STEPS="$(mktemp "$STATE/.steps.XXXXXX")"
    trap 'rm -f "$STEPS"' EXIT
fi
FAILED=0
START="$(date -Iseconds)"

log() { # line to log (and stdout in dry-run)
    local line
    line="$(date -Iseconds) $*"
    if ((DRY)); then echo "$line"; else echo "$line" >>"$LOG"; fi
}

now_ms() { echo $(($(date +%s%N) / 1000000)); }

write_heartbeat() {
    ((DRY)) && return 0
    python3 -I - "$STEPS" "$START" "$(date -Iseconds)" "$FAILED" >"$STATE/heartbeat-weekly.json.tmp" <<'PY' || return 0
import json, sys
steps = []
with open(sys.argv[1]) as handle:
    for line in handle:
        name, status, duration, command = line.rstrip("\n").split("\t", 3)
        steps.append({"step": name, "command": command, "exit_status": int(status),
                      "duration_ms": int(duration)})
json.dump({"start": sys.argv[2], "end": sys.argv[3], "failed": sys.argv[4] != "0",
           "steps": steps}, sys.stdout, indent=2)
print()
PY
    mv "$STATE/heartbeat-weekly.json.tmp" "$STATE/heartbeat-weekly.json"
}

# run_step NAME CMD... : run (or print), record status; never aborts the script.
# Sets STEP_RC. Exit 2 from an `autopilot` subcommand means "not installed yet" (skipped).
run_step() {
    local name="$1"
    shift
    if ((DRY)); then
        echo "[dry-run] $name: $*"
        STEP_RC=0
        return 0
    fi
    local t0 rc
    t0="$(now_ms)"
    log "step $name: $*"
    "$@" >>"$LOG" 2>&1
    rc=$?
    printf '%s\t%s\t%s\t%s\n' "$name" "$rc" "$(($(now_ms) - t0))" "${STEP_CMD:-${*//[$'\n\t']/ }}" >>"$STEPS"
    log "step $name: exit $rc"
    STEP_RC=$rc
    if ((rc == 2)) && [[ "$name" == autopilot-* ]]; then
        log "step $name: autopilot command not installed yet; continuing"
    elif ((rc != 0)); then
        FAILED=1
    fi
    return 0
}

# capture NAME CMD... : like run_step but stdout is kept in CAPTURED (stderr goes to the log).
capture() {
    local name="$1"
    shift
    CAPTURED=""
    if ((DRY)); then
        echo "[dry-run] $name: $*"
        STEP_RC=0
        return 0
    fi
    local t0 rc
    t0="$(now_ms)"
    CAPTURED="$("$@" 2>>"$LOG")"
    rc=$?
    printf '%s\t%s\t%s\t%s\n' "$name" "$rc" "$(($(now_ms) - t0))" "${*//[$'\n\t']/ }" >>"$STEPS"
    log "step $name: exit $rc"
    STEP_RC=$rc
    return 0
}

# --- lock ---
# Shared with daily.sh, but waited for: on Monday the 06:30 daily run (tier 2 screening) may still
# hold it at 07:30, and its digest describes Sunday, which this summary needs. A wait that times
# out is a failure (exit 1, in the heartbeat), never a silent skip.
LOCK_WAIT="${AUTOPILOT_LOCK_WAIT:-10800}"
if ((DRY)); then
    echo "[dry-run] flock -w $LOCK_WAIT $STATE/run.lock"
else
    exec 9>"$STATE/run.lock"
    if ! flock -w "$LOCK_WAIT" 9; then
        log "another autopilot run held the lock for ${LOCK_WAIT}s; weekly summary not made"
        FAILED=1
        write_heartbeat
        exit 1
    fi
fi

# --- step 0: switch ---
capture autopilot-enabled "${CLI[@]}" autopilot enabled
if ((STEP_RC == 4)); then
    log "autopilot off"
    write_heartbeat
    exit 0
elif ((STEP_RC != 0)); then
    # Fail closed: without a readable switch nothing runs (exit 2 = command not installed).
    log "autopilot switch unreadable (exit $STEP_RC); nothing done"
    FAILED=1
    write_heartbeat
    exit 1
fi

# --- the computed weekly summary (no model): a Markdown file ---
OUT="$STATE/weekly/$WEEK.md"
if ((!DRY)); then mkdir -p "$STATE/weekly"; fi
run_step weekly-summary "${CLI[@]}" autopilot weekly --week "$WEEK" --out "$OUT"
SUMMARY_RC=$STEP_RC

# --- tier 3: the agent-written weekly note and update plan (spec 4.3, 5.4) ---
# Per active project: record its digest, read the budget, then one `maintain-weekly` run (it
# writes one note and suggests one maintenance plan; it selects and runs nothing). Off unless the
# config sets tier3_weekly = true. A project's step order is digest, budget, stage; a cap reached
# stops further starts, any other budget failure stops them and fails the run (fail closed).
tier3_weekly() {
    if ((TIER3_WEEKLY == 0)); then
        log "tier 3 (weekly note): off in the config"
        return 0
    fi
    local projects=() slug
    capture autopilot-projects "${CLI[@]}" autopilot projects
    if ((DRY)); then
        projects=("<active-project>")
    elif ((STEP_RC == 2)); then
        log "tier 3 (weekly note): command not installed yet; skipped"
        return 0
    elif ((STEP_RC != 0)); then
        log "tier 3 (weekly note): projects unreadable (exit $STEP_RC); no run started"
        FAILED=1
        return 0
    elif [[ -n "$CAPTURED" ]]; then
        mapfile -t projects <<<"$CAPTURED"
    fi
    local any=0
    for slug in "${projects[@]}"; do
        [[ -n "$slug" ]] || continue
        any=1
        run_step "weekly-digest-$slug" "${CLI[@]}" --project "$slug" digest --record
        if ((STEP_RC != 0)); then
            log "tier 3 (weekly note): digest of $slug failed (exit $STEP_RC); no run for it"
            continue
        fi
        capture autopilot-budget "${CLI[@]}" autopilot budget
        if ((STEP_RC == 3)); then
            log "tier 3 (weekly note): daily cap reached; no further runs"
            break
        elif ((STEP_RC != 0)); then
            log "tier 3 (weekly note): budget unreadable (exit $STEP_RC); no further runs"
            FAILED=1
            break
        fi
        run_step "weekly-note-$slug" "${CLI[@]}" --project "$slug" queue process --stage maintain-weekly --cap 1 --wait
    done
    ((any)) || log "tier 3 (weekly note): no active projects"
}
tier3_weekly

if ((DRY)) || ((SUMMARY_RC == 0)); then
    run_step notify "${NOTIFY[@]}" -- "Factory: weekly summary ready" "$WEEK"
    # --- delivery hook: only when `weekly_delivery = "gmail-draft"` in the config ---
    if [[ "$WEEKLY_DELIVERY" == "gmail-draft" ]]; then
        run_step deliver-gmail-draft "$DELIVER" "$OUT"
    else
        log "weekly delivery not configured; the file is the result"
    fi
fi

write_heartbeat
log "done, failed=$FAILED"
exit "$FAILED"
