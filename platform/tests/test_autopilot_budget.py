"""The autopilot's daily budget read and tier 2 screening plan (slice 10, sections 5.2 and 4.2;
plan tasks T4 and T5). Runs come from the run-cost fixtures. No network, no model."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import timedelta

import pytest
from typer.testing import CliRunner

from factory.cli.main import app
from factory.clock import FixedClock
from factory.config import Settings
from factory.events.envelope import Actor
from factory.services import autopilot as ap
from factory.services import autopilot_settings as aps
from factory.services import runner as runner_service
from factory.services.context import Project
from tests.cli_helpers import _env
from tests.conftest import SESSION
from tests.test_run_costs import RUN_A, RUN_B, _finish, _log_bytes, _start, _synthetic_log

runner = CliRunner()


@pytest.fixture(autouse=True)
def _utc(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _human() -> Actor:
    return Actor(kind="human", id="obd", user="obd", session=SESSION)


def _priced_and_unpriced(project: Project) -> None:
    """RUN_A costs $0.50 (the synthetic log); RUN_B has an empty log and reports no cost."""
    _start(project, RUN_A, "screen", {"screen": 10})
    _finish(project, RUN_A, {"screen": 6}, project.blobs.put(_log_bytes(_synthetic_log())))
    _start(project, RUN_B, "screen", {"screen": 6})
    _finish(project, RUN_B, {"screen": 6}, project.blobs.put(b""), outcome="failed")


def _cli(settings: Settings, *args: str) -> object:
    return runner.invoke(app, ["autopilot", *args], env=_env(settings.root))


def test_budget_sums_todays_runs_and_lists_the_unpriced(
    settings: Settings, project: Project, clock: FixedClock
) -> None:
    aps.configure(settings, _human(), clock=clock, projects=("demo",))
    _priced_and_unpriced(project)
    b = ap.budget(settings, clock=clock)
    assert b.cap_usd == 5.0
    assert b.spent_usd == pytest.approx(0.5)
    # the run that reports no cost is counted at the conservative estimate, not as free
    assert b.unpriced_estimate_usd == pytest.approx(ap.UNPRICED_RUN_ESTIMATE_USD)
    assert b.remaining_usd == pytest.approx(4.5 - ap.UNPRICED_RUN_ESTIMATE_USD)
    assert b.exhausted is False
    assert b.unpriced_runs == (f"demo/{RUN_B}",)
    assert b.day == clock.now().date().isoformat()


def test_budget_excludes_runs_of_an_earlier_day(
    settings: Settings, project: Project, clock: FixedClock
) -> None:
    _priced_and_unpriced(project)
    clock.advance(timedelta(hours=24))
    b = ap.budget(settings, clock=clock)
    assert b.spent_usd == 0.0 and b.unpriced_runs == () and b.remaining_usd == 5.0


def test_budget_is_exhausted_when_the_cap_is_reached_exactly(
    settings: Settings, project: Project, clock: FixedClock
) -> None:
    aps.configure(settings, _human(), clock=clock, daily_cap_usd=0.5)
    _start(project, RUN_A, "screen", {"screen": 10})
    _finish(project, RUN_A, {"screen": 6}, project.blobs.put(_log_bytes(_synthetic_log())))
    b = ap.budget(settings, clock=clock)
    assert b.remaining_usd == 0.0 and b.exhausted is True


def test_unpriced_runs_alone_can_exhaust_the_budget(
    settings: Settings, project: Project, clock: FixedClock
) -> None:
    aps.configure(settings, _human(), clock=clock, daily_cap_usd=ap.UNPRICED_RUN_ESTIMATE_USD)
    _start(project, RUN_B, "screen", {"screen": 6})
    _finish(project, RUN_B, {"screen": 6}, project.blobs.put(b""), outcome="failed")
    b = ap.budget(settings, clock=clock)
    assert b.spent_usd == 0.0 and b.exhausted is True


def test_cli_budget_exit_codes_and_json(
    settings: Settings, project: Project, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _priced_and_unpriced(project)
    ok = _cli(settings, "budget")
    assert ok.exit_code == 0, ok.output  # type: ignore[attr-defined]
    assert "remaining" in ok.output  # type: ignore[attr-defined]
    data = json.loads(_cli(settings, "budget", "--json").output)  # type: ignore[attr-defined]
    assert set(data) == {
        "day",
        "cap_usd",
        "spent_usd",
        "remaining_usd",
        "exhausted",
        "unpriced_runs",
        "unpriced_estimate_usd",
    }
    # the CLI reads the system clock, the fixture runs carry the fixed one: give it the spent day
    aps.configure(settings, _human(), clock=clock, daily_cap_usd=0.25)
    spent_day = ap.budget(settings, clock=clock)
    assert spent_day.exhausted
    monkeypatch.setattr(ap, "budget", lambda *_a, **_k: spent_day)
    spent = _cli(settings, "budget")
    assert spent.exit_code == 3 and "remaining $0.00" in spent.output  # type: ignore[attr-defined]


def test_screen_plan_lists_active_projects_with_pending_screening(
    settings: Settings, project: Project, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    aps.configure(settings, _human(), clock=clock, projects=("demo",), screen_cap_per_project=40)
    counts = {"screen:ta:A": 7, "screen:ft:A": 3}
    monkeypatch.setattr(runner_service, "pending_units", lambda _p, stage: dict(counts))
    (target,) = ap.screen_plan(settings, clock=clock)
    assert (target.slug, target.pending, target.cap) == ("demo", 10, 10)
    counts.update({"screen:ta:A": 70})
    (target,) = ap.screen_plan(settings, clock=clock)
    assert (target.pending, target.cap) == (73, 40)
    counts.update({"screen:ta:A": 0, "screen:ft:A": 0})
    assert ap.screen_plan(settings, clock=clock) == ()
    out = _cli(settings, "screen-plan")
    assert out.exit_code == 0 and out.output == ""  # type: ignore[attr-defined]
    counts.update({"screen:ft:A": 2})
    out = _cli(settings, "screen-plan")
    assert out.output.split() == ["demo", "2"]  # type: ignore[attr-defined]


def test_screen_plan_skips_inactive_projects(
    settings: Settings, project: Project, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner_service, "pending_units", lambda _p, stage: {"screen:ta:A": 5})
    assert ap.screen_plan(settings, clock=clock) == ()  # demo not enrolled
