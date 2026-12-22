"""daily.sh behaviour with a fake `factory` CLI (no network, no real runtime)."""
import json
import os
import subprocess
from pathlib import Path

import pytest

DAILY = Path(__file__).resolve().parent.parent / "daily.sh"

FAKE = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_CALLS"
args="$*"
case "$args" in
  "autopilot enabled") if [ "${FAKE_OFF:-0}" = 1 ]; then echo off; exit 4; fi; if [ "${FAKE_NO_SWITCH:-0}" = 1 ]; then exit 2; fi; echo on ;;
  "autopilot projects") if [ "${FAKE_PROJECTS_FAIL:-0}" = 1 ]; then exit 3; fi; if [ "${FAKE_NO_PROJECTS:-0}" = 1 ]; then exit 0; fi; printf 'alpha\\nbeta\\n' ;;
  "autopilot digest --titles") if [ -n "${FAKE_TITLES:-}" ]; then printf '%s\\n' "$FAKE_TITLES"; else printf 'Paper A\\nPaper B\\n'; fi ;;
  "feed run --project alpha --due") [ "${FAKE_FEED_FAIL:-0}" = 1 ] && exit 3 ;;
esac
exit 0
"""


@pytest.fixture
def world(tmp_path: Path) -> dict[str, object]:
    fake = tmp_path / "fake-factory"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    notify = tmp_path / "fake-notify"
    notify.write_text('#!/usr/bin/env bash\necho "notify $*" >> "$FAKE_CALLS"\n')
    notify.chmod(0o755)
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        f'runtime_dir = "{tmp_path}"\nproject_root = "{tmp_path}/data"\n'
        f'cli_command = "{fake}"\nnotify_command = "{notify}"\nnotices_budget = 7\n'
    )
    state = tmp_path / "state"
    env = {
        **os.environ,
        "AUTOPILOT_CONFIG": str(cfg),
        "AUTOPILOT_STATE_DIR": str(state),
        "FAKE_CALLS": str(tmp_path / "calls.txt"),
    }
    return {"env": env, "state": state, "calls": tmp_path / "calls.txt"}


def run(world: dict[str, object], *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
    env = {**world["env"], **extra}  # type: ignore[dict-item]
    return subprocess.run(
        ["bash", str(DAILY), *args], env=env, capture_output=True, text=True, timeout=60, check=False
    )


def calls(world: dict[str, object]) -> list[str]:
    path: Path = world["calls"]  # type: ignore[assignment]
    return path.read_text().splitlines() if path.exists() else []


def test_happy_path(world: dict[str, object]) -> None:
    result = run(world)
    assert result.returncode == 0, result.stderr
    got = calls(world)
    for slug in ("alpha", "beta"):
        assert f"feed run --project {slug} --due" in got
        assert f"watch run --project {slug} --due" in got
    assert not any("--all" in c for c in got)
    assert "--project alpha notices check --budget 7" in got
    assert "--project beta notices check --budget 7" in got
    assert "autopilot digest --record" in got
    assert any(c.startswith("notify -- Factory: today's papers Paper A") for c in got)
    beat = json.loads((world["state"] / "heartbeat.json").read_text())  # type: ignore[operator]
    assert beat["failed"] is False
    assert {"step", "command", "exit_status", "duration_ms"} <= set(beat["steps"][0])


def test_off_does_nothing_else(world: dict[str, object]) -> None:
    result = run(world, FAKE_OFF="1")
    assert result.returncode == 0
    assert calls(world) == ["autopilot enabled"]
    log = next((world["state"] / "logs").glob("*.log")).read_text()  # type: ignore[operator]
    assert "autopilot off" in log


def test_unreadable_switch_fails_closed(world: dict[str, object]) -> None:
    result = run(world, FAKE_NO_SWITCH="1")
    assert result.returncode == 1
    assert calls(world) == ["autopilot enabled"]


def test_lock_held_exits_zero_untouched(world: dict[str, object]) -> None:
    state: Path = world["state"]  # type: ignore[assignment]
    state.mkdir(parents=True)
    holder = subprocess.Popen(["flock", str(state / "run.lock"), "sleep", "30"])
    try:
        import time

        time.sleep(0.5)
        result = run(world)
        assert result.returncode == 0
        assert calls(world) == []
    finally:
        holder.kill()
        holder.wait()


def test_failing_step_does_not_stop_others(world: dict[str, object]) -> None:
    result = run(world, FAKE_FEED_FAIL="1")
    assert result.returncode == 1
    got = calls(world)
    assert "watch run --project alpha --due" in got
    assert "autopilot digest --record" in got
    beat = json.loads((world["state"] / "heartbeat.json").read_text())  # type: ignore[operator]
    assert beat["failed"] is True
    assert any(s["step"] == "feed-alpha" and s["exit_status"] == 3 for s in beat["steps"])


def test_dry_run_calls_nothing(world: dict[str, object]) -> None:
    result = run(world, "--dry-run")
    assert result.returncode == 0
    assert calls(world) == []
    assert "[dry-run] feed-<active-project>:" in result.stdout
    assert not (world["state"] / "heartbeat.json").exists()  # type: ignore[operator]


def test_inactive_project_never_called(world: dict[str, object]) -> None:
    run(world)
    assert not any("gamma" in c for c in calls(world))


def test_no_active_projects_goes_to_digest(world: dict[str, object]) -> None:
    result = run(world, FAKE_NO_PROJECTS="1")
    assert result.returncode == 0
    got = calls(world)
    assert not any(c.startswith(("feed", "watch")) for c in got)
    assert "autopilot digest --record" in got
    log = next((world["state"] / "logs").glob("*.log")).read_text()  # type: ignore[operator]
    assert "no active projects" in log


def test_projects_read_failure_skips_tier1(world: dict[str, object]) -> None:
    result = run(world, FAKE_PROJECTS_FAIL="1")
    assert result.returncode == 1
    got = calls(world)
    assert not any(c.startswith(("feed", "watch")) for c in got)


def test_dry_run_writes_nothing(world: dict[str, object]) -> None:
    state: Path = world["state"]  # type: ignore[assignment]
    result = run(world, "--dry-run")
    assert result.returncode == 0
    assert not state.exists()


def test_notification_args_safe(world: dict[str, object]) -> None:
    run(world, FAKE_TITLES="-x <b>&")
    got = calls(world)
    assert "notify -- Factory: today's papers -x &lt;b&gt;&amp;" in got
    beat = json.loads((world["state"] / "heartbeat.json").read_text())  # type: ignore[operator]
    step = next(s for s in beat["steps"] if s["step"] == "notify")
    assert step["command"] == "fake-notify 1 titles"


INSTALL = DAILY.parent / "install.sh"
UNINSTALL = DAILY.parent / "uninstall.sh"


def _install_env(tmp_path: Path) -> dict[str, str]:
    sysctl = tmp_path / "fake-systemctl"
    sysctl.write_text('#!/usr/bin/env bash\necho "systemctl $*" >> "$FAKE_CALLS"\n')
    sysctl.chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    return {
        **os.environ,
        "HOME": str(home),
        "SYSTEMCTL": str(sysctl),
        "FAKE_CALLS": str(tmp_path / "sc.txt"),
    }


def test_install_dry_run_prints_unit_only(tmp_path: Path) -> None:
    env = _install_env(tmp_path)
    result = subprocess.run(
        ["bash", str(INSTALL), "--dry-run"], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert f"ExecStart={DAILY}" in result.stdout
    path_line = next(x for x in result.stdout.splitlines() if x.startswith("Environment=PATH="))
    assert "/usr/bin" in path_line
    assert "Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=%t/bus" in result.stdout
    assert not (tmp_path / "home" / ".config").exists()
    assert not (tmp_path / "sc.txt").exists()


def test_install_refuses_without_uv(tmp_path: Path) -> None:
    env = {**_install_env(tmp_path), "PATH": "/nonexistent"}
    result = subprocess.run(
        ["/usr/bin/bash", str(INSTALL), "--dry-run"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "uv" in result.stderr


def test_install_and_uninstall_roundtrip(tmp_path: Path) -> None:
    env = _install_env(tmp_path)
    unit_dir = tmp_path / "home" / ".config" / "systemd" / "user"
    subprocess.run(["bash", str(INSTALL)], env=env, capture_output=True, check=True)
    service = unit_dir / "rf-autopilot-daily.service"
    timer = unit_dir / "rf-autopilot-daily.timer"
    assert service.is_file() and not service.is_symlink()
    assert timer.is_file() and not timer.is_symlink()
    assert f"ExecStart={DAILY}" in service.read_text()
    for _ in range(2):  # idempotent
        subprocess.run(["bash", str(UNINSTALL)], env=env, capture_output=True, check=True)
    assert not service.exists() and not timer.exists()
