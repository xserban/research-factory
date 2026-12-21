"""The autopilot settings (decisions 175, 176): events, fold, service and CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import select
from typer.testing import CliRunner

from factory.cli.main import app
from factory.clock import FixedClock
from factory.config import Settings
from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.events.reader import read_all
from factory.model.autopilot import MAX_SCREEN_CAP, AutopilotConfigured, AutopilotDigestRecorded
from factory.services import autopilot_settings as aps
from factory.services.factory_scope import open_factory_scope
from factory.services.project import init_project
from factory.services.runner import MAX_UNIT_CAP
from tests.cli_helpers import _env
from tests.conftest import SESSION

BLOB = "sha256:" + "a" * 64
runner = CliRunner()


@pytest.fixture
def settings(tmp_path: Path, clock: FixedClock) -> Settings:
    s = Settings(root=tmp_path, user="obd")
    for slug in ("agentic-science", "chest-ct-vlm", "other"):
        init_project(s, slug, "pilot", session=SESSION, clock=clock)
    return s


def _human() -> Actor:
    return Actor(kind="human", id="obd", user="obd", session=SESSION)


def _events(settings: Settings, clock: FixedClock, kind: str) -> list[object]:
    scope = open_factory_scope(settings, session=SESSION, clock=clock)
    return [e for e in read_all(scope.paths.events_dir, scope.catalog) if e.type == kind]


def test_model_cap_matches_runner() -> None:
    assert MAX_SCREEN_CAP == MAX_UNIT_CAP


@pytest.mark.parametrize(
    "bad",
    [
        {"daily_cap_usd": 0},
        {"daily_cap_usd": 100.01},
        {"screen_cap_per_project": 0},
        {"screen_cap_per_project": MAX_UNIT_CAP + 1},
        {"projects": ("b", "a")},
        {"projects": ("a", "a")},
        {"projects": ("Bad_Slug",)},
    ],
)
def test_payload_bounds(bad: dict[str, object]) -> None:
    base: dict[str, object] = {
        "enabled": True,
        "projects": ("a",),
        "daily_cap_usd": 5.0,
        "screen_cap_per_project": 20,
    }
    with pytest.raises(ValueError):
        AutopilotConfigured.model_validate({**base, **bad})


def test_digest_payload() -> None:
    AutopilotDigestRecorded(cutoff="2026-12-21T06:00:00Z", blob=BLOB, counts={"new": 3})
    with pytest.raises(ValueError):
        AutopilotDigestRecorded(cutoff="yesterday", blob=BLOB, counts={})


def test_defaults_without_event(settings: Settings, clock: FixedClock) -> None:
    now = aps.current(settings, clock=clock)
    assert (now.enabled, now.projects, now.daily_cap_usd, now.screen_cap_per_project) == (
        False,
        (),
        5.0,
        20,
    )
    assert not now.configured
    assert not (settings.root / "factory").exists()


def test_configure_merges_and_latest_wins(settings: Settings, clock: FixedClock) -> None:
    aps.configure(settings, _human(), clock=clock, projects=["other", "agentic-science"])
    aps.configure(settings, _human(), clock=clock, enabled=True)
    aps.configure(settings, _human(), clock=clock, daily_cap_usd=7.5, screen_cap_per_project=3)
    now = aps.current(settings, clock=clock)
    assert now.enabled and now.projects == ("agentic-science", "other")
    assert (now.daily_cap_usd, now.screen_cap_per_project) == (7.5, 3)
    assert len(_events(settings, clock, "autopilot.configured")) == 3


@pytest.mark.parametrize("kind", ["system", "agent"])
def test_non_human_refused_nothing_written(
    settings: Settings, clock: FixedClock, kind: str
) -> None:
    extra = {"model": "m", "skill": "rf-x@abcdef12"} if kind == "agent" else {}
    actor = Actor.model_validate(
        {"kind": kind, "id": "factory", "user": "obd", "session": SESSION, **extra}
    )
    with pytest.raises(FactoryValidationError):
        aps.configure(settings, actor, clock=clock, enabled=True)
    assert not (settings.root / "factory").exists()


def test_scope_refuses_non_human_configured_and_fold_ignores_it(
    settings: Settings, clock: FixedClock
) -> None:
    scope = open_factory_scope(settings, session=SESSION, clock=clock)
    payload = AutopilotConfigured(
        enabled=True, projects=(), daily_cap_usd=5.0, screen_cap_per_project=20
    )
    with pytest.raises(FactoryValidationError):
        scope.record([scope.events.make("autopilot.configured", payload, scope.system_actor())])
    assert _events(settings, clock, "autopilot.configured") == []


def test_guard_failing_event_does_not_count(settings: Settings, clock: FixedClock) -> None:
    from factory.events.writer import EventWriter  # noqa: F401

    scope = open_factory_scope(settings, session=SESSION, clock=clock)
    payload = AutopilotConfigured(
        enabled=True, projects=(), daily_cap_usd=5.0, screen_cap_per_project=20
    )
    # hand-written by a system actor, bypassing the service guard
    scope.writer.append([scope.events.make("autopilot.configured", payload, scope.system_actor())])
    assert not aps.current(settings, clock=clock).configured


@pytest.mark.parametrize(
    "kwargs",
    [
        {"projects": ["missing"]},
        {"projects": ["Bad_Slug"]},
        {"daily_cap_usd": 0.0},
        {"daily_cap_usd": 100.5},
        {"screen_cap_per_project": 0},
        {"screen_cap_per_project": MAX_UNIT_CAP + 1},
    ],
)
def test_configure_refuses_invalid(
    settings: Settings, clock: FixedClock, kwargs: dict[str, object]
) -> None:
    with pytest.raises(FactoryValidationError):
        aps.configure(settings, _human(), clock=clock, **kwargs)  # type: ignore[arg-type]
    assert _events(settings, clock, "autopilot.configured") == []


def test_digest_fold_system_only(settings: Settings, clock: FixedClock) -> None:
    scope = open_factory_scope(settings, session=SESSION, clock=clock)
    payload = AutopilotDigestRecorded(cutoff="2026-12-21T06:00:00Z", blob=BLOB, counts={"new": 3})
    scope.record([scope.events.make("autopilot.digest_recorded", payload, scope.system_actor())])
    with pytest.raises(FactoryValidationError):
        scope.record([scope.events.make("autopilot.digest_recorded", payload, scope.human_actor())])
    table = scope.tables["digests"]
    rows = scope.read(lambda c: c.execute(select(table)).mappings().all())
    assert len(rows) == 1 and json.loads(rows[0]["counts"]) == {"new": 3}


def test_confidential_project_not_eligible(settings: Settings, clock: FixedClock) -> None:
    from unittest.mock import patch

    from factory.model.paper_reviews import RunRow

    real = aps.list_runs

    def fake(project):  # type: ignore[no-untyped-def]
        if project.paths.slug != "other":
            return real(project)
        row = RunRow.model_construct(confidential=True)
        return [row]

    with patch.object(aps, "list_runs", fake):
        assert aps.eligible_projects(settings, clock=clock) == ["agentic-science", "chest-ct-vlm"]
        with pytest.raises(FactoryValidationError):
            aps.configure(settings, _human(), clock=clock, projects=["other"])


def test_install_defaults(settings: Settings, clock: FixedClock) -> None:
    assert aps.install_defaults(settings, _human(), clock=clock) is not None
    now = aps.current(settings, clock=clock)
    assert not now.enabled and now.projects == ("agentic-science", "chest-ct-vlm")
    assert aps.install_defaults(settings, _human(), clock=clock) is None
    assert len(_events(settings, clock, "autopilot.configured")) == 1


def test_install_defaults_skips_missing_projects(tmp_path: Path, clock: FixedClock) -> None:
    s = Settings(root=tmp_path, user="obd")
    init_project(s, "chest-ct-vlm", "pilot", session=SESSION, clock=clock)
    aps.install_defaults(s, _human(), clock=clock)
    assert aps.current(s, clock=clock).projects == ("chest-ct-vlm",)


# --- CLI ---


def _run(settings: Settings, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(app, ["autopilot", *args], env=_env(settings.root))


def test_cli_surface(settings: Settings) -> None:
    r = _run(settings, "enabled")
    assert (r.exit_code, r.stdout.strip()) == (4, "off")
    assert _run(settings, "install-defaults").exit_code == 0
    assert "nothing written" in _run(settings, "install-defaults").stdout
    assert _run(settings, "on").exit_code == 0
    r = _run(settings, "enabled")
    assert (r.exit_code, r.stdout.strip()) == (0, "on")
    assert _run(settings, "projects").stdout.split() == ["agentic-science", "chest-ct-vlm"]
    assert _run(settings, "projects", "--add", "other").exit_code == 0
    assert _run(settings, "projects", "--remove", "chest-ct-vlm").exit_code == 0
    assert _run(settings, "projects").stdout.split() == ["agentic-science", "other"]
    assert _run(settings, "projects", "--set", "chest-ct-vlm", "other").exit_code == 0
    assert _run(settings, "projects").stdout.split() == ["chest-ct-vlm", "other"]
    assert _run(settings, "cap", "--usd", "6", "--screen", "9").exit_code == 0
    shown = json.loads(_run(settings, "show").stdout)
    assert shown["enabled"] is True and shown["daily_cap_usd"] == 6.0
    assert shown["screen_cap_per_project"] == 9 and shown["actor"] == "obd"
    assert _run(settings, "off").exit_code == 0
    assert _run(settings, "enabled").exit_code == 4


def test_cli_refusals(settings: Settings) -> None:
    assert _run(settings, "projects", "--set", "nope").exit_code == 2
    assert _run(settings, "cap", "--usd", "0").exit_code == 2
    assert _run(settings, "cap").exit_code == 2
    assert _run(settings, "projects", "--set", "a", "--add").exit_code == 2
    assert _run(settings, "show").exit_code == 0


def test_concurrent_configure_does_not_lose_an_update(
    settings: Settings, clock: FixedClock
) -> None:
    """A second writer arriving while the first validates must not be overwritten by a merge
    computed from a stale read: both changes survive."""
    import threading
    from unittest.mock import patch

    aps.configure(settings, _human(), clock=clock, projects=["other"])
    real = aps.eligible_projects
    other_done = threading.Event()
    started: list[threading.Thread] = []

    def other_writer() -> None:
        aps.configure(settings, _human(), clock=clock, enabled=True)
        other_done.set()

    def hooked(s: Settings, *, clock: FixedClock) -> list[str]:
        if not started:  # only the first (outer) call races
            thread = threading.Thread(target=other_writer)
            started.append(thread)
            thread.start()
            other_done.wait(timeout=1.0)  # finishes here only if the lock does not exclude it
        return real(s, clock=clock)

    with patch.object(aps, "eligible_projects", hooked):
        aps.configure(settings, _human(), clock=clock, daily_cap_usd=7.5)
    started[0].join(timeout=10)
    now = aps.current(settings, clock=clock)
    assert now.enabled is True and now.daily_cap_usd == 7.5 and now.projects == ("other",)
