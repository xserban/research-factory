#!/usr/bin/env bash
# Link the autopilot units into the user systemd directory and enable the timer.
# Run only after the researcher's go. Undo with uninstall.sh.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/systemd/user"
mkdir -p "$DEST"
for unit in rf-autopilot-daily.service rf-autopilot-daily.timer; do
    ln -sf "$HERE/systemd/$unit" "$DEST/$unit"
done
systemctl --user daemon-reload
systemctl --user enable --now rf-autopilot-daily.timer
echo "installed; next run:"
systemctl --user list-timers rf-autopilot-daily.timer --no-pager
