#!/usr/bin/env bash
# Generate the autopilot daily and weekly service units (absolute ExecStart, explicit PATH), copy the timer, enable it.
# Run only after the researcher's go. Undo with uninstall.sh.
# Usage: install.sh [--dry-run]   (--dry-run prints both units and timers, writes nothing)
# Env: SYSTEMCTL (default "systemctl"), HOME (unit directory is $HOME/.config/systemd/user).
set -euo pipefail
SRC="${BASH_SOURCE[0]}"
[[ "$SRC" == */* ]] && SRC="${SRC%/*}" || SRC=.
HERE="$(cd "$SRC" && pwd)"
DEST="$HOME/.config/systemd/user"
SYSTEMCTL="${SYSTEMCTL:-systemctl}"
DRY=0
[[ "${1:-}" == "--dry-run" ]] && DRY=1

UV="$(command -v uv || true)"
if [[ -z "$UV" ]]; then
    echo "install.sh: 'uv' not found on PATH; refusing to install (the daily run needs it)" >&2
    exit 1
fi
dirs=()
for tool in "$UV" "$(command -v notify-send || true)" "$(command -v flock || true)"; do
    [[ -n "$tool" ]] && dirs+=("${tool%/*}")
done
dirs+=(/usr/bin /bin)
UNIT_PATH=""
for d in "${dirs[@]}"; do
    case ":$UNIT_PATH:" in *":$d:"*) ;; *) UNIT_PATH="${UNIT_PATH:+$UNIT_PATH:}$d" ;; esac
done

unit() { # NAME DESCRIPTION SCRIPT
    cat <<UNIT
[Unit]
Description=$2

[Service]
Type=oneshot
ExecStart=$HERE/$3
Environment=PATH=$UNIT_PATH
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=%t/bus
UNIT
}

JOBS=(daily weekly)
description() { # JOB
    if [[ "$1" == daily ]]; then echo "Research Factory autopilot daily run"; else echo "Research Factory autopilot weekly summary"; fi
}

if ((DRY)); then
    for job in "${JOBS[@]}"; do
        echo "# rf-autopilot-$job.service"
        unit "$job" "$(description "$job")" "$job.sh"
        echo "# rf-autopilot-$job.timer"
        cat "$HERE/systemd/rf-autopilot-$job.timer"
    done
    exit 0
fi
mkdir -p "$DEST"
for job in "${JOBS[@]}"; do
    unit "$job" "$(description "$job")" "$job.sh" >"$DEST/rf-autopilot-$job.service"
    rm -f "$DEST/rf-autopilot-$job.timer"
    cp "$HERE/systemd/rf-autopilot-$job.timer" "$DEST/rf-autopilot-$job.timer"
done
"$SYSTEMCTL" --user daemon-reload
for job in "${JOBS[@]}"; do
    "$SYSTEMCTL" --user enable --now "rf-autopilot-$job.timer"
done
echo "installed; next runs:"
"$SYSTEMCTL" --user list-timers 'rf-autopilot-*.timer' --no-pager
