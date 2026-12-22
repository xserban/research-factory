#!/usr/bin/env bash
# Autopilot daily run: tier 1 (mechanical intake), tier 2 (screening, budgeted, off unless
# configured), selected plan items (tier 3, off unless configured) and the daily digest.
# See README.md.
# Usage: daily.sh [--dry-run]
# Exit: 0 all steps ok (or off / lock held), 1 some step failed.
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

if ((DRY)); then
    LOG=/dev/stderr
    STEPS=/dev/null
else
    mkdir -p "$STATE/logs"
    LOG="$STATE/logs/$(date +%F).log"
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
    python3 -I - "$STEPS" "$START" "$(date -Iseconds)" "$FAILED" >"$STATE/heartbeat.json.tmp" <<'PY' || return 0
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
    mv "$STATE/heartbeat.json.tmp" "$STATE/heartbeat.json"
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
if ((DRY)); then
    echo "[dry-run] flock -n $STATE/run.lock"
else
    exec 9>"$STATE/run.lock"
    if ! flock -n 9; then
        log "another autopilot run holds the lock; exiting"
        exit 0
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

# --- tier 1: mechanical intake, only for active projects (spec 4.7) ---
capture autopilot-projects "${CLI[@]}" autopilot projects
TIER1=1
if ((DRY)); then
    PROJECTS=("<active-project>")
elif ((STEP_RC == 0)); then
    mapfile -t PROJECTS <<<"$CAPTURED"
else
    PROJECTS=()
    TIER1=0
    ((STEP_RC == 2)) || FAILED=1 # exit 2 = command not installed yet
fi
ACTIVE=0
if ((TIER1)); then
    for slug in "${PROJECTS[@]}"; do
        [[ -n "$slug" ]] || continue
        ACTIVE=1
        run_step "feed-$slug" "${CLI[@]}" feed run --project "$slug" --due
        run_step "watch-$slug" "${CLI[@]}" watch run --project "$slug" --due # exit 1 = partial
        run_step "notices-$slug" "${CLI[@]}" --project "$slug" notices check --budget "$NOTICES_BUDGET"
    done
    ((ACTIVE)) || log "no active projects"
else
    log "projects unreadable (exit $STEP_RC); tier 1 skipped"
fi

# --- tier 2: judgement on intake (screening; spec 4.2) ---
# One `screen` run per planned project (pending units, cap from the settings), the budget read
# before each start. Off unless the config sets tier2_screening = true. Full-text fetch for the
# papers added from the feed follows each run (the runner's watcher runs `queue advance`).
tier2_screening() {
    if ((TIER2_SCREENING == 0)); then
        log "tier 2 (screening): off in the config"
        return 0
    fi
    if ((TIER1 == 0)) || ((ACTIVE == 0)); then
        log "tier 2 (screening): no active projects"
        return 0
    fi
    local targets=() line slug cap
    capture autopilot-screen-plan "${CLI[@]}" autopilot screen-plan
    if ((DRY)); then
        targets=("<active-project> <cap>")
    elif ((STEP_RC == 2)); then
        log "tier 2 (screening): command not installed yet; skipped"
        return 0
    elif ((STEP_RC != 0)); then
        log "tier 2 (screening): plan unreadable (exit $STEP_RC); no run started"
        FAILED=1
        return 0
    elif [[ -n "$CAPTURED" ]]; then
        mapfile -t targets <<<"$CAPTURED"
    fi
    ((${#targets[@]})) || log "tier 2 (screening): nothing pending"
    for line in "${targets[@]}"; do
        read -r slug cap <<<"$line"
        [[ -n "${slug:-}" && -n "${cap:-}" ]] || continue
        capture autopilot-budget "${CLI[@]}" autopilot budget
        if ((STEP_RC == 3)); then
            log "tier 2 (screening): daily cap reached; no further runs today"
            break
        elif ((STEP_RC != 0)); then
            # Fail closed: an unreadable budget never lets a run spend.
            log "tier 2 (screening): budget unreadable (exit $STEP_RC); no further runs"
            FAILED=1
            break
        fi
        run_step "screen-$slug" "${CLI[@]}" --project "$slug" queue process --stage screen --cap "$cap" --wait
    done
}
tier2_screening

# --- full-text fetch (no model, no cost): the promoted works of each active project with no
# document and no attempt yet, whatever brought them in (the watch included), as the system ---
if ((TIER1)); then
    for slug in "${PROJECTS[@]}"; do
        [[ -n "$slug" ]] || continue
        run_step "fetch-$slug" "${CLI[@]}" --project "$slug" autopilot fetch --limit 20
    done
fi

# --- selected plan items (spec 4.4): the items the researcher ticked in the weekly plan ---
# Per active project up to ITEMS_PER_PROJECT items, one `autopilot execute --wait` each, the budget
# read before each start. Off unless the config sets tier3_execute = true. Exit 5 = nothing
# pending (next project); exit 3 of the budget ends all starts; any other failure ends that
# project's items and marks the run failed (fails closed).
ITEMS_PER_PROJECT=3
tier3_execute() {
    if ((TIER3_EXECUTE == 0)); then
        log "selected plan items: off in the config"
        return 0
    fi
    if ((TIER1 == 0)) || ((ACTIVE == 0)); then
        log "selected plan items: no active projects"
        return 0
    fi
    local slug n
    for slug in "${PROJECTS[@]}"; do
        [[ -n "$slug" ]] || continue
        for ((n = 1; n <= ITEMS_PER_PROJECT; n++)); do
            capture autopilot-budget "${CLI[@]}" autopilot budget
            if ((STEP_RC == 3)); then
                log "selected plan items: daily cap reached; no further items today"
                return 0
            elif ((STEP_RC != 0)); then
                log "selected plan items: budget unreadable (exit $STEP_RC); no further items"
                FAILED=1
                return 0
            fi
            capture "execute-$slug-$n" "${CLI[@]}" --project "$slug" autopilot execute --wait
            if ((STEP_RC == 5)); then
                break
            elif ((STEP_RC != 0)); then
                log "selected plan items: $slug failed (exit $STEP_RC); no further items for it"
                FAILED=1
                break
            fi
            [[ -z "$CAPTURED" ]] || log "selected plan items: $slug: ${CAPTURED//$'\n'/ }"
            ((DRY)) && break
        done
    done
}
tier3_execute

# --- daily digest and notification ---
run_step autopilot-digest "${CLI[@]}" autopilot digest --record
if ((DRY)) || ((STEP_RC == 0)); then
    capture autopilot-titles "${CLI[@]}" autopilot digest --titles
    if ((DRY)); then
        echo "[dry-run] notify: ${NOTIFY[*]} -- \"Factory: today's papers\" \"<titles>\""
    elif ((STEP_RC == 0)) && [[ -n "$CAPTURED" ]]; then
        # Pango markup: escape & < > ; `--` stops option parsing for titles starting with "-".
        BODY="$(sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g' <<<"$CAPTURED")"
        STEP_CMD="${NOTIFY[0]##*/} $(wc -l <<<"$CAPTURED") titles"
        run_step notify "${NOTIFY[@]}" -- "Factory: today's papers" "$BODY"
        STEP_CMD=""
    fi
fi

write_heartbeat
log "done, failed=$FAILED"
exit "$FAILED"
