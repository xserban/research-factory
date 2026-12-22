# ruff: noqa: F811
"""The autopilot's computed weekly summary (slice 10, section 4.3, interim content).

Digests are recorded directly with chosen cutoffs; nothing here reads any source but them."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from factory.cli.main import app
from factory.clock import FixedClock
from factory.config import Settings
from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.model.autopilot import (
    DailyDigest,
    DigestCost,
    DigestPaper,
    DigestProject,
)
from factory.services import autopilot as ap
from factory.services import autopilot_settings as aps
from factory.services.context import Project
from tests.cli_helpers import _env
from tests.conftest import SESSION
from tests.test_factory_feed import world  # noqa: F401 - fixture
from tests.test_run_costs import RUN_A, RUN_B, _finish, _log_bytes, _start, _synthetic_log

runner = CliRunner()


@pytest.fixture(autouse=True)
def _utc(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _paper(title: str, score: float | None = None, url: str | None = "") -> DigestPaper:
    link = f"https://arxiv.org/abs/{title.replace(' ', '')}" if url == "" else url
    return DigestPaper(title=title, url=link, score=score, badges=())


def _row(slug: str, n: int = 1, waiting: int = 0) -> DigestProject:
    return DigestProject(
        slug=slug,
        new_candidates=n,
        screened=2 * n,
        includes=n,
        fulltexts=n,
        waiting=waiting,
        failed_runs=n,
    )


def _put(
    settings: Settings,
    cutoff: str,
    *,
    top: tuple[DigestPaper, ...] = (),
    rows: tuple[DigestProject, ...] = (),
    spent: float = 0.0,
    cap: float = 5.0,
) -> None:
    when = datetime.fromisoformat(cutoff)
    digest = DailyDigest(
        day=when.astimezone().date().isoformat(),
        cutoff=cutoff,
        since=None,
        ranker_trained=True,
        top=top,
        projects=rows,
        cost=DigestCost(spent_usd=spent, cap_usd=cap, unpriced_runs=0),
    )
    ap.record_built_digest(settings, digest, clock=FixedClock(when), session=SESSION)


def _enable(settings: Settings, clock: FixedClock, *slugs: str) -> None:
    human = Actor(kind="human", id="obd", user="obd", session=SESSION)
    aps.configure(settings, human, clock=clock, enabled=True, projects=slugs)


# clock fixture: Saturday 2026-10-31 12:00 UTC, in ISO week 2026-W44 (Mon 10-26 .. Sun 11-01).


def test_default_week_is_the_last_one_ended(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    assert ap.weekly_summary(settings, clock=clock).week == "2026-W43"
    clock.advance(datetime(2026, 11, 2, 0, 0, tzinfo=UTC) - clock.now())  # Monday 00:00
    assert ap.weekly_summary(settings, clock=clock).week == "2026-W44"
    assert ap.weekly_summary(settings, clock=clock, week="2026-W41").week == "2026-W41"


def test_a_bad_week_is_refused(settings: Settings, clock: FixedClock) -> None:
    for bad in ("2026-44", "2026-W54", "W44", ""):
        with pytest.raises(FactoryValidationError):
            ap.weekly_summary(settings, clock=clock, week=bad)


def test_week_boundaries_follow_local_time(
    world: tuple[Settings, Project, Project], clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, _, _ = world
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    _enable(settings, clock, "alpha")
    # A digest describes the local day before its cutoff.
    # 23:30 UTC Mon 26 Oct is Tue 00:30 local: describes Monday 26, week 44 (in UTC: Sunday, 43).
    _put(settings, "2026-10-26T23:30:00+00:00", rows=(_row("alpha"),))
    # 22:30 UTC Mon 2 Nov is 23:30 local Monday: describes Sunday 1 Nov, still week 44.
    _put(settings, "2026-11-02T22:30:00+00:00", rows=(_row("alpha"),))
    # 23:30 UTC Mon 2 Nov is Tue 00:30 local: describes Monday 2 Nov, week 45.
    _put(settings, "2026-11-02T23:30:00+00:00", rows=(_row("alpha"),))
    s = ap.weekly_summary(settings, clock=clock, week="2026-W44")
    assert s.days_covered == 2 and s.start == "2026-10-26" and s.end == "2026-11-01"
    assert [p.new_candidates for p in s.projects] == [2]


def test_missing_days_are_listed_up_to_today(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _enable(settings, clock, "alpha")
    _put(settings, "2026-10-27T06:30:00+00:00", rows=(_row("alpha"),))  # describes the 26th
    _put(settings, "2026-10-27T18:00:00+00:00", rows=(_row("alpha"),))  # same day
    _put(settings, "2026-10-29T06:30:00+00:00", rows=(_row("alpha"),))  # describes the 28th
    s = ap.weekly_summary(settings, clock=clock, week="2026-W44")  # clock is Saturday 31st
    assert s.days_covered == 2
    # Saturday itself is described only by Sunday's digest: not missing yet
    assert s.days_missing == ("2026-10-27", "2026-10-29", "2026-10-30")
    past = ap.weekly_summary(settings, clock=clock, week="2026-W43")
    assert past.days_covered == 0 and len(past.days_missing) == 7 and past.top == ()


def test_papers_are_deduplicated_ordered_and_capped(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _enable(settings, clock, "alpha")
    _put(
        settings,
        "2026-10-27T06:30:00+00:00",
        top=(_paper("None first"), _paper("Mid", 0.5), _paper("Low", 0.1)),
    )
    _put(
        settings,
        "2026-10-28T06:30:00+00:00",
        top=(
            _paper("Mid again", 0.5, url="https://arxiv.org/abs/Mid"),  # same url
            _paper("Low", 0.1, url=None),  # same title, no url
            _paper("High", 0.9),
            _paper("High", 0.3, url="https://arxiv.org/abs/Other"),  # same title, another work
            _paper("Null too"),
        ),
    )
    s = ap.weekly_summary(settings, clock=clock, week="2026-W44")
    assert [p.title for p in s.top] == ["High", "Mid", "High", "Low", "None first", "Null too"]
    for day in range(29, 32):
        _put(
            settings,
            f"2026-10-{day}T06:30:00+00:00",
            top=tuple(_paper(f"P{day}-{i}", 0.2 + i / 100) for i in range(5)),
        )
    assert len(ap.weekly_summary(settings, clock=clock, week="2026-W44").top) == 10


def test_totals_sum_and_waiting_comes_from_the_last_digest(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _enable(settings, clock, "alpha")
    _put(settings, "2026-10-27T06:30:00+00:00", rows=(_row("alpha", 1, waiting=9),), spent=0.5)
    _put(settings, "2026-10-27T20:00:00+00:00", rows=(_row("alpha", 2, waiting=4),), spent=1.25)
    _put(settings, "2026-10-28T06:30:00+00:00", rows=(_row("alpha", 3, waiting=7),), spent=2.0)
    s = ap.weekly_summary(settings, clock=clock, week="2026-W44")
    (row,) = s.projects
    assert (row.new_candidates, row.screened, row.includes) == (6, 12, 6)
    assert (row.fulltexts, row.failed_runs, row.waiting) == (6, 6, 7)
    # spend is read from the run logs, not from the digests: there are no runs here
    assert s.spent_usd == 0.0 and s.cap_usd_per_day == 5.0


def test_spend_is_the_cost_of_the_runs_started_in_the_week(
    settings: Settings, project: Project, clock: FixedClock
) -> None:
    _start(project, RUN_A, "screen", {"screen": 10})  # at the clock: Saturday 31 Oct, week 44
    _finish(project, RUN_A, {"screen": 6}, project.blobs.put(_log_bytes(_synthetic_log())))
    _start(project, RUN_B, "screen", {"screen": 6})
    _finish(project, RUN_B, {"screen": 6}, project.blobs.put(b""), outcome="failed")
    assert ap.weekly_summary(settings, clock=clock, week="2026-W44").spent_usd == pytest.approx(0.5)
    assert ap.weekly_summary(settings, clock=clock, week="2026-W43").spent_usd == 0.0


def test_inactive_projects_are_absent(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _enable(settings, clock, "alpha")
    _put(settings, "2026-10-27T06:30:00+00:00", rows=(_row("alpha"), _row("beta"), _row("gone")))
    s = ap.weekly_summary(settings, clock=clock, week="2026-W44")
    assert [p.slug for p in s.projects] == ["alpha"]


def test_markdown_has_subject_papers_projects_spend_and_hub_line(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _enable(settings, clock, "alpha", "beta")
    badge = DigestPaper(title="Great", url="https://arxiv.org/abs/G", score=0.91, badges=("alpha",))
    _put(
        settings,
        "2026-10-27T06:30:00+00:00",
        top=(badge, _paper("No link", url=None)),
        rows=(_row("alpha", 2, waiting=3), _row("beta")),
        spent=1.5,
    )
    md = ap.render_weekly_markdown(ap.weekly_summary(settings, clock=clock, week="2026-W44"))
    lines = md.splitlines()
    assert lines[0] == "Subject: Research Factory — week 2026-W44" and lines[1] == ""
    assert "## Papers of the week" in md
    assert "1. [Great](https://arxiv.org/abs/G) [alpha] (score 0.91)" in md
    assert "2. No link" in md
    assert "- alpha: 2 new candidates, 4 screened, 2 included, 2 full texts" in md
    assert "3 waiting for you, 2 failed runs" in md
    assert "Agent spend: $0.00 over the week (cap $5.00 a day)" in md
    assert "No digest on: 2026-10-27" in md
    assert md.rstrip().endswith("/autopilot/")
    assert "http://" not in md.split("Open the hub")[-1] and "localhost" not in md


def test_empty_week_renders_without_papers(settings: Settings, clock: FixedClock) -> None:
    md = ap.render_weekly_markdown(ap.weekly_summary(settings, clock=clock))
    assert md.startswith("Subject: Research Factory — week 2026-W43\n\n")
    assert "No papers were recorded" in md


def _cli(settings: Settings, *args: str) -> object:
    return runner.invoke(app, ["autopilot", *args], env=_env(settings.root))


def test_cli_weekly_prints_json_and_writes_out(
    world: tuple[Settings, Project, Project], clock: FixedClock, tmp_path: Path
) -> None:
    settings, _, _ = world
    _enable(settings, clock, "alpha")
    _put(settings, "2026-10-27T06:30:00+00:00", top=(_paper("Solo", 0.4),), rows=(_row("alpha"),))
    plain = _cli(settings, "weekly", "--week", "2026-W44")
    assert plain.exit_code == 0  # type: ignore[attr-defined]
    assert plain.output.startswith("Subject: Research Factory — week 2026-W44")  # type: ignore[attr-defined]
    data = json.loads(_cli(settings, "weekly", "--week", "2026-W44", "--json").output)  # type: ignore[attr-defined]
    assert data["week"] == "2026-W44" and data["top"][0]["title"] == "Solo"
    out = tmp_path / "deep" / "dir" / "w.md"
    done = _cli(settings, "weekly", "--week", "2026-W44", "--out", str(out))
    assert done.exit_code == 0  # type: ignore[attr-defined]
    assert out.read_text(encoding="utf-8").startswith("Subject: Research Factory")
    bad = _cli(settings, "weekly", "--week", "nope")
    assert bad.exit_code == 2  # type: ignore[attr-defined]
