#!/usr/bin/env bash
# Reverse install.sh.
set -euo pipefail
DEST="$HOME/.config/systemd/user"
systemctl --user disable --now rf-autopilot-daily.timer || true
rm -f "$DEST/rf-autopilot-daily.service" "$DEST/rf-autopilot-daily.timer"
systemctl --user daemon-reload
echo "uninstalled"
