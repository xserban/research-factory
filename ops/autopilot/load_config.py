"""Print shell assignments for the autopilot scripts (stdlib only; run with python3 -I).

Usage: load_config.py [config.toml]. A missing file means all defaults.
Output is shlex-quoted `NAME=value` lines meant for `eval`.
"""

import shlex
import sys
import tomllib
from pathlib import Path

# Default runtime: the checkout this script is in (ops/autopilot/ -> repository root).
MAIN_CHECKOUT = str(Path(__file__).resolve().parents[2])


def load(path: Path) -> dict[str, str]:
    raw: dict[str, object] = {}
    if path.is_file():
        with path.open("rb") as handle:
            raw = tomllib.load(handle)
    runtime = str(raw.get("runtime_dir", MAIN_CHECKOUT))
    return {
        "RUNTIME_DIR": runtime,
        "PROJECT_ROOT": str(raw.get("project_root", f"{runtime}/data")),
        "NOTIFY_COMMAND": str(raw.get("notify_command", "notify-send")),
        "NOTICES_BUDGET": str(int(str(raw.get("notices_budget", 50)))),
        "WEEKLY_DELIVERY": str(raw.get("weekly_delivery", "none")),
        "TIER2_SCREENING": "1" if raw.get("tier2_screening", False) is True else "0",
        "TIER3_WEEKLY": "1" if raw.get("tier3_weekly", False) is True else "0",
        "TIER3_EXECUTE": "1" if raw.get("tier3_execute", False) is True else "0",
        "CLI_COMMAND": str(raw.get("cli_command", "")),
    }


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("config.toml")
    for name, value in load(path).items():
        print(f"{name}={shlex.quote(value)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
