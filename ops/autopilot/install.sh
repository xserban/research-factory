#!/usr/bin/env bash
# Generate the autopilot service unit (absolute ExecStart, explicit PATH), copy the timer, enable it.
# Run only after the researcher's go. Undo with uninstall.sh.
# Usage: install.sh [--dry-run]   (--dry-run prints the unit and writes nothing)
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

unit() {
    cat <<UNIT
[Unit]
Description=Research Factory autopilot daily run

[Service]
Type=oneshot
ExecStart=$HERE/daily.sh
Environment=PATH=$UNIT_PATH
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=%t/bus
UNIT
}

if ((DRY)); then
    unit
    exit 0
fi
mkdir -p "$DEST"
unit >"$DEST/rf-autopilot-daily.service"
rm -f "$DEST/rf-autopilot-daily.timer"
cp "$HERE/systemd/rf-autopilot-daily.timer" "$DEST/rf-autopilot-daily.timer"
"$SYSTEMCTL" --user daemon-reload
"$SYSTEMCTL" --user enable --now rf-autopilot-daily.timer
echo "installed; next run:"
"$SYSTEMCTL" --user list-timers rf-autopilot-daily.timer --no-pager
