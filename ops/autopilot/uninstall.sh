#!/usr/bin/env bash
# Reverse install.sh; safe to run twice. Env: SYSTEMCTL, HOME as in install.sh.
set -euo pipefail
DEST="$HOME/.config/systemd/user"
SYSTEMCTL="${SYSTEMCTL:-systemctl}"
for job in daily weekly; do
    "$SYSTEMCTL" --user disable --now "rf-autopilot-$job.timer" || true
    rm -f "$DEST/rf-autopilot-$job.service" "$DEST/rf-autopilot-$job.timer"
done
"$SYSTEMCTL" --user daemon-reload || true
echo "uninstalled"
