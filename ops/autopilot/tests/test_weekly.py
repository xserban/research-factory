# ruff: noqa: E501 - the fake CLI is a shell script kept on one line per case
"""weekly.sh behaviour with a fake `factory` CLI and a fake delivery script."""

import json
import os
import subprocess
from pathlib import Path

import pytest

WEEKLY = Path(__file__).resolve().parent.parent / "weekly.sh"
INSTALL = WEEKLY.parent / "install.sh"

FAKE = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_CALLS"
case "$*" in
  "autopilot enabled") if [ "${FAKE_OFF:-0}" = 1 ]; then echo off; exit 4; fi; echo on ;;
  "autopilot projects") printf 'alpha\\nbeta\\n' ;;
  "autopilot budget")
    n=$(grep -c '^autopilot budget$' "$FAKE_CALLS")
    if [ "${FAKE_BUDGET_FAIL:-0}" = 1 ]; then exit 1; fi
    if [ "${FAKE_BUDGET_CAP_AT:-0}" = "$n" ]; then exit 3; fi
    echo 4.0 ;;
  *\\ digest\\ --record) if [ "${FAKE_DIGEST_FAIL_FOR:-}" = "$2" ]; then exit 1; fi ;;
  autopilot\\ weekly\\ --week\\ *\\ --out\\ *)
    if [ "${FAKE_WEEKLY_FAIL:-0}" = 1 ]; then exit 3; fi
    args="$*"; out="${args##* --out }"; mkdir -p "$(dirname "$out")"; printf 'Subject: x\\n\\nbody\\n' > "$out" ;;
esac
exit 0
"""


def _world(
    tmp_path: Path, delivery: str | None, tier3: bool = False
) -> dict[str, object]:
    fake = tmp_path / "fake-factory"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    notify = tmp_path / "fake-notify"
    notify.write_text('#!/usr/bin/env bash\necho "notify $*" >> "$FAKE_CALLS"\n')
    notify.chmod(0o755)
    deliver = tmp_path / "fake-deliver"
    deliver.write_text('#!/usr/bin/env bash\necho "deliver $*" >> "$FAKE_CALLS"\n')
    deliver.chmod(0o755)
    cfg = tmp_path / "config.toml"
    extra = "" if delivery is None else f'weekly_delivery = "{delivery}"\n'
    extra += "tier3_weekly = true\n" if tier3 else ""
    cfg.write_text(
        f'runtime_dir = "{tmp_path}"\nproject_root = "{tmp_path}/data"\n'
        f'cli_command = "{fake}"\nnotify_command = "{notify}"\n{extra}'
    )
    state = tmp_path / "state"
    env = {
        **os.environ,
        "AUTOPILOT_CONFIG": str(cfg),
        "AUTOPILOT_STATE_DIR": str(state),
        "AUTOPILOT_DELIVER_SCRIPT": str(deliver),
        "AUTOPILOT_WEEK": "2026-W44",
        "FAKE_CALLS": str(tmp_path / "calls.txt"),
    }
    return {"env": env, "state": state, "calls": tmp_path / "calls.txt"}


@pytest.fixture
def world(tmp_path: Path) -> dict[str, object]:
    return _world(tmp_path, None)


def run(
    world: dict[str, object], *args: str, **extra: str
) -> subprocess.CompletedProcess[str]:
    env = {**world["env"], **extra}  # type: ignore[dict-item]
    return subprocess.run(
        ["bash", str(WEEKLY), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def calls(world: dict[str, object]) -> list[str]:
    path: Path = world["calls"]  # type: ignore[assignment]
    return path.read_text().splitlines() if path.exists() else []


def test_happy_path_writes_file_notifies_and_does_not_deliver(
    world: dict[str, object],
) -> None:
    result = run(world)
    assert result.returncode == 0, result.stderr
    state: Path = world["state"]  # type: ignore[assignment]
    got = calls(world)
    assert any(c.startswith("autopilot weekly --week 2026-W44 --out ") for c in got)
    assert (state / "weekly" / "2026-W44.md").read_text().startswith("Subject: x")
    assert "notify -- Factory: weekly summary ready 2026-W44" in got
    assert not any(c.startswith("deliver") for c in got)
    beat = json.loads((state / "heartbeat-weekly.json").read_text())
    assert beat["failed"] is False
    assert [s["step"] for s in beat["steps"]] == [
        "autopilot-enabled",
        "weekly-summary",
        "notify",
    ]
    assert not (state / "heartbeat.json").exists()


def test_off_does_nothing_else(world: dict[str, object]) -> None:
    result = run(world, FAKE_OFF="1")
    assert result.returncode == 0
    assert calls(world) == ["autopilot enabled"]


def test_delivery_called_only_when_configured(tmp_path: Path) -> None:
    for value, expected in (("gmail-draft", True), ("none", False), ("smtp", False)):
        sub = tmp_path / value
        sub.mkdir()
        world = _world(sub, value)
        assert run(world).returncode == 0
        delivered = [c for c in calls(world) if c.startswith("deliver ")]
        assert bool(delivered) is expected
        if expected:
            assert delivered[0].endswith("state/weekly/2026-W44.md")


def test_failed_summary_skips_notification_and_delivery(tmp_path: Path) -> None:
    world = _world(tmp_path, "gmail-draft")
    result = run(world, FAKE_WEEKLY_FAIL="1")
    assert result.returncode == 1
    got = calls(world)
    assert not any(c.startswith(("notify", "deliver")) for c in got)
    beat = json.loads((world["state"] / "heartbeat-weekly.json").read_text())  # type: ignore[operator]
    assert beat["failed"] is True


def test_dry_run_writes_and_calls_nothing(tmp_path: Path) -> None:
    world = _world(tmp_path, "gmail-draft")
    result = run(world, "--dry-run")
    assert result.returncode == 0
    assert calls(world) == []
    assert not world["state"].exists()  # type: ignore[attr-defined]
    assert "[dry-run] weekly-summary:" in result.stdout
    assert "[dry-run] deliver-gmail-draft:" in result.stdout


def test_stub_delivery_logs_and_exits_zero(tmp_path: Path) -> None:
    stub = WEEKLY.parent / "deliver_gmail_draft.sh"
    done = subprocess.run(
        ["bash", str(stub), "f.md"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0 and "gmail delivery not configured yet" in done.stdout


def test_install_dry_run_prints_both_units(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    result = subprocess.run(
        ["bash", str(INSTALL), "--dry-run"],
        env={**os.environ, "HOME": str(home)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert f"ExecStart={WEEKLY.parent / 'daily.sh'}" in result.stdout
    assert f"ExecStart={WEEKLY}" in result.stdout
    assert "OnCalendar=Mon *-*-* 07:30" in result.stdout
    assert (
        result.stdout.count("Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=%t/bus")
        == 2
    )
    assert not (home / ".config").exists()


def test_waits_for_the_daily_lock_then_runs(world: dict[str, object]) -> None:
    state: Path = world["state"]  # type: ignore[assignment]
    state.mkdir(parents=True)
    holder = subprocess.Popen(["flock", str(state / "run.lock"), "sleep", "2"])
    try:
        import time

        time.sleep(0.3)
        result = run(world, AUTOPILOT_LOCK_WAIT="20")
        assert result.returncode == 0, result.stderr
        assert any(c.startswith("autopilot weekly") for c in calls(world))
    finally:
        holder.kill()
        holder.wait()


def test_lock_wait_timeout_fails_visibly(world: dict[str, object]) -> None:
    state: Path = world["state"]  # type: ignore[assignment]
    state.mkdir(parents=True)
    holder = subprocess.Popen(["flock", str(state / "run.lock"), "sleep", "30"])
    try:
        import time

        time.sleep(0.3)
        result = run(world, AUTOPILOT_LOCK_WAIT="1")
        assert result.returncode == 1
        assert calls(world) == []
        beat = json.loads((state / "heartbeat-weekly.json").read_text())
        assert beat["failed"] is True
    finally:
        holder.kill()
        holder.wait()


TIER3 = [
    "--project alpha digest --record",
    "autopilot budget",
    "--project alpha queue process --stage maintain-weekly --cap 1 --wait",
    "--project beta digest --record",
    "autopilot budget",
    "--project beta queue process --stage maintain-weekly --cap 1 --wait",
]


def test_tier3_is_off_by_default(world: dict[str, object]) -> None:
    assert run(world).returncode == 0
    assert not any("maintain-weekly" in c or "digest" in c for c in calls(world))
    assert "autopilot projects" not in calls(world)


def test_tier3_runs_digest_budget_stage_per_project_in_order(tmp_path: Path) -> None:
    world = _world(tmp_path, None, tier3=True)
    result = run(world)
    assert result.returncode == 0, result.stderr
    got = calls(world)
    assert [c for c in got if c in TIER3] == TIER3
    assert got.index("autopilot projects") > got.index(
        next(c for c in got if c.startswith("autopilot weekly"))
    )
    assert got.index(TIER3[-1]) < got.index(
        "notify -- Factory: weekly summary ready 2026-W44"
    )
    beat = json.loads((world["state"] / "heartbeat-weekly.json").read_text())  # type: ignore[operator]
    assert beat["failed"] is False
    assert "weekly-note-beta" in [s["step"] for s in beat["steps"]]


def test_tier3_cap_reached_stops_further_starts(tmp_path: Path) -> None:
    world = _world(tmp_path, None, tier3=True)
    result = run(world, FAKE_BUDGET_CAP_AT="2")
    assert result.returncode == 0
    got = calls(world)
    assert TIER3[2] in got
    assert not any("--project beta" in c for c in got if "queue process" in c)
    assert "--project beta digest --record" in got  # recorded before its budget read
    assert "notify -- Factory: weekly summary ready 2026-W44" in got


def test_tier3_unreadable_budget_fails_closed(tmp_path: Path) -> None:
    world = _world(tmp_path, None, tier3=True)
    result = run(world, FAKE_BUDGET_FAIL="1")
    assert result.returncode == 1
    got = calls(world)
    assert not any("queue process" in c for c in got)
    assert got.count("autopilot budget") == 1
    beat = json.loads((world["state"] / "heartbeat-weekly.json").read_text())  # type: ignore[operator]
    assert beat["failed"] is True


def test_tier3_failed_digest_skips_that_project_only(tmp_path: Path) -> None:
    world = _world(tmp_path, None, tier3=True)
    result = run(world, FAKE_DIGEST_FAIL_FOR="alpha")
    assert result.returncode == 1
    got = calls(world)
    assert TIER3[2] not in got
    assert TIER3[5] in got


def test_tier3_dry_run_prints_and_writes_nothing(tmp_path: Path) -> None:
    world = _world(tmp_path, None, tier3=True)
    result = run(world, "--dry-run")
    assert result.returncode == 0
    assert calls(world) == []
    assert not world["state"].exists()  # type: ignore[attr-defined]
    for name in (
        "weekly-digest-<active-project>",
        "autopilot-budget",
        "weekly-note-<active-project>",
    ):
        assert f"[dry-run] {name}:" in result.stdout
