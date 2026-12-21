#!/usr/bin/env bash
# Reverse install.sh; safe to run twice. Env: SYSTEMCTL, HOME as in install.sh.
set -euo pipefail
DEST="$HOME/.config/systemd/user"
SYSTEMCTL="${SYSTEMCTL:-systemctl}"
"$SYSTEMCTL" --user disable --now rf-autopilot-daily.timer || true
rm -f "$DEST/rf-autopilot-daily.service" "$DEST/rf-autopilot-daily.timer"
"$SYSTEMCTL" --user daemon-reload || true
echo "uninstalled"
