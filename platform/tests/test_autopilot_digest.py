# ruff: noqa: F811
"""The autopilot's daily digest, status, CLI and MCP reads (slice 10, section 4.6; T3, T3a).

Feed worlds come from `test_factory_feed` (hand-written fetches, a fake embedder); counts come
from the real fixtures of the screening and run-cost tests. No network, no model."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from factory.cli.main import app
from factory.clock import FixedClock
from factory.config import Settings
from factory.events.envelope import Actor
from factory.events.reader import read_all
from factory.model.autopilot import AutopilotDigestRecorded, DailyDigest
from factory.services import autopilot as ap
from factory.services import autopilot_settings as aps
from factory.services import factory_feed as ff
from factory.services import factory_feed_actions as acts
from factory.services.context import Project
from factory.services.factory_scope import open_factory_scope
from tests.cli_helpers import _env
from tests.conftest import SESSION
from tests.extraction_helpers import screened  # noqa: F401 - fixture
from tests.helpers import open_session
from tests.test_factory_feed import (  # noqa: F401 - `world` is a fixture
    VECTORS,
    FakeEmbedder,
    _fetch,
    _rec,
    _vec,
    world,
)
from tests.test_run_costs import (
    RUN_A,
    RUN_B,
    _finish,
    _log_bytes,
    _start,
    _synthetic_log,
)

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


def _rank(settings: Settings, clock: FixedClock) -> None:
    ff.rank_pool(settings, FakeEmbedder(), session=SESSION, clock=clock)


def _enable(settings: Settings, clock: FixedClock, *slugs: str) -> None:
    aps.configure(settings, _human(), clock=clock, enabled=True, projects=slugs)


def _titles(d: DailyDigest) -> list[str]:
    return [p.title for p in d.top]


def _later(clock: FixedClock, hours: int = 1) -> None:
    clock.advance(timedelta(hours=hours))


# --- top papers ---


def test_untrained_digest_is_newest_first_capped_at_five(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, a, _ = world
    VECTORS.update({"Paper 5": _vec(0.8, 0.5), "Paper 6": _vec(0, 0.3, 1)})
    _fetch(a, 3, [_rec(5, submitted="2026-11-20"), _rec(6, submitted="2026-11-20")])
    _rank(settings, clock)
    _enable(settings, clock, "alpha", "beta")
    _later(clock)
    d = ap.daily_digest(settings, clock=clock)
    assert d.ranker_trained is False and d.since is None
    assert _titles(d) == ["Paper 2", "Paper 3", "Paper 4", "Paper 5", "Paper 6"]
    assert d.top[0].url == "https://arxiv.org/abs/2611.00002"
    assert d.top[0].score is None
    assert "alpha" in d.top[0].badges or "beta" in d.top[0].badges
    assert d.day == "2026-10-31" and d.cutoff.startswith("2026-10-31T13:00:")


def test_trained_flag_follows_the_ranker(
    world: tuple[Settings, Project, Project],
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings, _, _ = world
    _rank(settings, clock)
    real = acts.ranker_status(settings, clock=clock)
    monkeypatch.setattr(
        ap, "ranker_status", lambda s, *, clock: real.__class__(**{**vars(real), "version": 1})
    )
    assert ap.daily_digest(settings, clock=clock).ranker_trained is True


def test_reacted_and_saved_papers_are_skipped(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _rank(settings, clock)
    _enable(settings, clock, "alpha", "beta")
    acts.react(settings, entry_id="2611.00002", reaction="dislike", session=SESSION, clock=clock)
    acts.react(settings, entry_id="2611.00003", reaction="save", session=SESSION, clock=clock)
    _later(clock)
    assert _titles(ap.daily_digest(settings, clock=clock)) == ["Paper 4", "Paper 1"]


def test_since_chain_shows_only_papers_fetched_after_the_last_record(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, a, _ = world
    _rank(settings, clock)
    _enable(settings, clock, "alpha", "beta")
    _later(clock)
    first_id = ap.record_digest(settings, clock=clock)
    first = ap.latest_digest(settings)
    assert first is not None and first.since is None and len(first.top) == 4
    assert first_id.startswith("ev_")
    _later(clock)
    VECTORS.update({"Paper 5": _vec(0.8, 0.5), "Paper 6": _vec(0, 0.3, 1)})
    _fetch(a, 3, [_rec(5), _rec(6)])
    _rank(settings, clock)
    _later(clock)
    ap.record_digest(settings, clock=clock)
    second = ap.latest_digest(settings)
    assert second is not None and second.since == first.cutoff
    assert sorted(_titles(second)) == ["Paper 5", "Paper 6"]
    # nothing new: an empty top, and still a record
    _later(clock)
    ap.record_digest(settings, clock=clock)
    third = ap.latest_digest(settings)
    assert third is not None and third.top == () and third.since == second.cutoff


def test_record_writes_one_system_event_with_blob_and_counts(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _rank(settings, clock)
    _enable(settings, clock, "alpha", "beta")
    _later(clock)
    ap.record_digest(settings, clock=clock)
    scope = open_factory_scope(settings, session=SESSION, clock=clock)
    (event,) = [
        e
        for e in read_all(scope.paths.events_dir, scope.catalog)
        if e.type == "autopilot.digest_recorded"
    ]
    assert event.actor.kind == "system"
    payload = AutopilotDigestRecorded.model_validate(event.payload)
    stored = DailyDigest.model_validate(scope.blobs.get_json(payload.blob))
    assert stored.cutoff == payload.cutoff
    assert payload.counts["top"] == len(stored.top) == 4


def test_hub_page_shows_the_recorded_digest(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    from factory.services import site_autopilot as sa

    settings, _, _ = world
    _rank(settings, clock)
    _enable(settings, clock, "alpha", "beta")
    _later(clock)
    ap.record_digest(settings, clock=clock)
    recorded = ap.latest_digest(settings)
    shown = sa.latest_digest(settings)
    assert recorded is not None and shown == recorded.model_dump(mode="json")
    assert shown["top"] and shown["top"][0]["title"] == recorded.top[0].title


def test_default_state_dir_is_the_checkout_ops_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUTOPILOT_STATE_DIR", raising=False)
    found = ap.default_state_dir()
    assert found is not None and found.parts[-3:] == ("ops", "autopilot", "state")


def test_latest_digest_is_none_without_a_record(settings: Settings) -> None:
    assert ap.latest_digest(settings) is None


# --- per-project counts and cost ---


def test_inactive_projects_are_absent_and_the_list_is_sorted(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _enable(settings, clock, "alpha", "beta")
    _later(clock)
    assert [p.slug for p in ap.daily_digest(settings, clock=clock).projects] == ["alpha", "beta"]
    aps.configure(settings, _human(), clock=clock, projects=("beta",))
    assert [p.slug for p in ap.daily_digest(settings, clock=clock).projects] == ["beta"]


def test_cost_counts_todays_runs_and_the_unpriced(
    settings: Settings, project: Project, clock: FixedClock
) -> None:
    _enable(settings, clock, "demo")
    blob = project.blobs.put(_log_bytes(_synthetic_log()))
    _start(project, RUN_A, "screen", {"screen": 10})
    _finish(project, RUN_A, {"screen": 6}, blob)
    _start(project, RUN_B, "screen", {"screen": 6})
    _finish(project, RUN_B, {"screen": 6}, project.blobs.put(b""), outcome="failed")
    _later(clock)
    d = ap.daily_digest(settings, clock=clock)
    assert d.cost.spent_usd == pytest.approx(0.5)
    assert d.cost.unpriced_runs == 1
    assert d.cost.cap_usd == 5.0
    (row,) = d.projects
    assert row.failed_runs == 1
    # the next day's digest neither sees these runs in its cost nor in its window
    _later(clock, 24)
    later = ap.daily_digest(settings, clock=clock, since=d.cutoff)
    assert later.cost.spent_usd == 0.0 and later.projects[0].failed_runs == 0


def test_screening_counts_and_the_window(
    settings: Settings,
    project: Project,
    screened: list[str],
    clock: FixedClock,
) -> None:
    _enable(settings, clock, "demo")
    _later(clock)
    d = ap.daily_digest(settings, clock=clock)
    (row,) = d.projects
    assert row.screened > 0 and row.includes > 0
    assert row.includes <= row.screened
    assert row.new_candidates > 0 and row.fulltexts > 0
    from factory.services.human_queue import human_queue

    assert row.waiting == sum(i.count for i in human_queue(project).items)
    # the window starts after everything: all counts go to zero
    _later(clock)
    after = ap.daily_digest(settings, clock=clock, since=d.cutoff).projects[0]
    assert (after.new_candidates, after.screened, after.includes, after.fulltexts) == (0, 0, 0, 0)


# --- rendering ---


def test_markdown_lists_papers_projects_cost_and_the_date_order_sentence(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _rank(settings, clock)
    _enable(settings, clock, "alpha")
    _later(clock)
    text = ap.render_markdown(ap.daily_digest(settings, clock=clock))
    assert "ordered by date: the ranker is not trained yet" in text
    assert "1. " in text and "Paper 2" in text
    assert "alpha" in text and "$0.00 of $5.00" in text
    trained = ap.daily_digest(settings, clock=clock).model_copy(update={"ranker_trained": True})
    assert "ordered by date" not in ap.render_markdown(trained)


# --- status ---


def test_status_without_and_with_a_heartbeat(
    world: tuple[Settings, Project, Project], clock: FixedClock, tmp_path: Path
) -> None:
    settings, _, _ = world
    _enable(settings, clock, "alpha")
    state = tmp_path / "state"
    state.mkdir()
    timer = tmp_path / "rf-autopilot-daily.timer"
    s = ap.status(settings, clock=clock, state_dir=state, timer_path=timer)
    assert s.enabled and s.projects == ("alpha",) and s.heartbeat is None
    assert s.timers_installed is False and s.last_digest_cutoff is None
    (act,) = s.activity
    assert act.slug == "alpha" and act.last_watch_cycle is None
    assert act.last_feed_fetch is not None and act.last_feed_fetch.startswith("2026-10-31T12:00")
    (state / "heartbeat.json").write_text(json.dumps({"failed": 0, "steps": []}))
    timer.write_text("")
    s = ap.status(settings, clock=clock, state_dir=state, timer_path=timer)
    assert s.heartbeat == {"failed": 0, "steps": []} and s.timers_installed is True


def test_status_reads_the_state_dir_from_the_environment(
    settings: Settings, clock: FixedClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "heartbeat.json").write_text("{not json")
    monkeypatch.setenv("AUTOPILOT_STATE_DIR", str(tmp_path))
    assert ap.status(settings, clock=clock, timer_path=tmp_path / "x").heartbeat is None
    (tmp_path / "heartbeat.json").write_text('{"a": 1}')
    assert ap.status(settings, clock=clock, timer_path=tmp_path / "x").heartbeat == {"a": 1}


# --- CLI ---


def _cli(settings: Settings, *args: str) -> object:
    return runner.invoke(app, ["autopilot", *args], env=_env(settings.root))


def test_cli_titles_prints_nothing_and_exits_zero_with_no_papers(settings: Settings) -> None:
    result = _cli(settings, "digest", "--titles")
    assert result.exit_code == 0 and result.output == ""  # type: ignore[attr-defined]


def test_cli_digest_markdown_json_record_and_titles(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _rank(settings, clock)
    aps.configure(settings, _human(), clock=clock, projects=("alpha", "beta"))
    plain = _cli(settings, "digest")
    assert plain.exit_code == 0 and "Paper" in plain.output  # type: ignore[attr-defined]
    as_json = _cli(settings, "digest", "--json")
    data = json.loads(as_json.output)  # type: ignore[attr-defined]
    assert set(data) == {
        "day",
        "cutoff",
        "since",
        "ranker_trained",
        "top",
        "projects",
        "cost",
    }
    assert ap.latest_digest(settings) is None  # reading records nothing
    recorded = _cli(settings, "digest", "--record")
    assert recorded.exit_code == 0 and "Paper" in recorded.output  # type: ignore[attr-defined]
    assert ap.latest_digest(settings) is not None
    titles = _cli(settings, "digest", "--titles")
    lines = titles.output.splitlines()  # type: ignore[attr-defined]
    assert titles.exit_code == 0 and len(lines) == 4 and all(x.startswith("Paper") for x in lines)


def test_cli_status_text_and_json(settings: Settings) -> None:
    text = _cli(settings, "status")
    assert text.exit_code == 0 and "off" in text.output  # type: ignore[attr-defined]
    data = json.loads(_cli(settings, "status", "--json").output)  # type: ignore[attr-defined]
    assert data["enabled"] is False and data["heartbeat"] is None


# --- MCP ---


@pytest.mark.anyio
async def test_mcp_tools_read_and_are_refused_to_a_pass_session(
    world: tuple[Settings, Project, Project],
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from factory.mcp import server as mcp_server
    from factory.services.access import TOOL_PERMISSIONS

    settings, _, _ = world
    _rank(settings, clock)
    aps.configure(settings, _human(), clock=clock, projects=("alpha", "beta"))
    assert TOOL_PERMISSIONS["autopilot_status"].value == "project:read"
    assert TOOL_PERMISSIONS["autopilot_digest"].value == "project:read"
    async with open_session(settings, clock) as session:
        digest = await session.call("autopilot_digest", project="alpha")
        status = await session.call("autopilot_status", project="alpha")
        assert digest["ok"] is True, digest
        assert digest["data"]["top"][0]["title"] == "Paper 2"
        assert status["ok"] is True and status["data"]["enabled"] is False
        monkeypatch.setattr(mcp_server.passes_service, "is_pass_session", lambda *_: True)
        refused = await session.call("autopilot_digest", project="alpha")
        assert refused["ok"] is False
        assert (await session.call("autopilot_status", project="alpha"))["ok"] is False


# --- eligibility is read at read time ---


def _make_ineligible(monkeypatch: pytest.MonkeyPatch, slug: str) -> None:
    from factory.model.paper_reviews import RunRow

    real = aps.list_runs

    def fake(project):  # type: ignore[no-untyped-def]
        if project.paths.slug != slug:
            return real(project)
        return [RunRow.model_construct(confidential=True)]

    monkeypatch.setattr(aps, "list_runs", fake)


def test_a_stored_project_that_became_ineligible_is_nowhere_active(
    world: tuple[Settings, Project, Project], clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, _, _ = world
    _enable(settings, clock, "alpha", "beta")
    _later(clock)
    _make_ineligible(monkeypatch, "beta")
    assert aps.active_projects(aps.current(settings, clock=clock), settings, clock=clock) == (
        "alpha",
    )
    assert [p.slug for p in ap.daily_digest(settings, clock=clock).projects] == ["alpha"]
    now = ap.status(settings, clock=clock)
    assert now.projects == ("alpha",) and [a.slug for a in now.activity] == ["alpha"]
    shown = _cli(settings, "projects")
    assert shown.output.split() == ["alpha"]  # type: ignore[attr-defined]


def test_spend_counts_runs_of_eligible_projects_even_when_inactive(
    settings: Settings, project: Project, clock: FixedClock
) -> None:
    _enable(settings, clock)  # no project active
    blob = project.blobs.put(_log_bytes(_synthetic_log()))
    _start(project, RUN_A, "screen", {"screen": 10})
    _finish(project, RUN_A, {"screen": 6}, blob)
    _later(clock)
    assert ap.daily_digest(settings, clock=clock).cost.spent_usd == pytest.approx(0.5)


def test_a_stored_project_whose_folder_is_gone_does_not_crash_the_digest(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    import shutil

    settings, _, _ = world
    _enable(settings, clock, "alpha", "beta")
    shutil.rmtree(settings.root / "projects" / "beta")
    _later(clock)
    assert [p.slug for p in ap.daily_digest(settings, clock=clock).projects] == ["alpha"]
    assert ap.status(settings, clock=clock).projects == ("alpha",)
    ap.record_digest(settings, clock=clock)


def test_cli_projects_add_and_remove_with_no_slugs_are_refused(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _enable(settings, clock, "alpha")
    before = aps.current(settings, clock=clock).event_id
    for flag in ("--add", "--remove"):
        result = _cli(settings, "projects", flag)
        assert result.exit_code == 2  # type: ignore[attr-defined]
    assert aps.current(settings, clock=clock).event_id == before
    cleared = _cli(settings, "projects", "--set")
    assert cleared.exit_code == 0  # type: ignore[attr-defined]
    assert aps.current(settings, clock=clock).projects == ()


def test_first_fetched_reads_only_active_projects(
    world: tuple[Settings, Project, Project], clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, a, b = world
    _enable(settings, clock, "alpha")
    read: list[Path] = []
    real = ap.feed_events

    def spy(events_dir: Path, catalog: object) -> object:
        read.append(events_dir)
        return real(events_dir, catalog)  # type: ignore[arg-type]

    monkeypatch.setattr(ap, "feed_events", spy)
    ap.daily_digest(settings, clock=clock)
    assert read == [a.paths.events_dir] and b.paths.events_dir not in read


def test_latest_digest_takes_a_clock(settings: Settings, clock: FixedClock) -> None:
    assert ap.latest_digest(settings, clock=clock) is None


@pytest.mark.anyio
async def test_mcp_returns_rows_only_for_the_named_project(
    world: tuple[Settings, Project, Project], clock: FixedClock
) -> None:
    settings, _, _ = world
    _rank(settings, clock)
    _enable(settings, clock, "alpha", "beta")
    _later(clock)
    async with open_session(settings, clock) as session:
        digest = await session.call("autopilot_digest", project="alpha")
        status = await session.call("autopilot_status", project="alpha")
        assert [p["slug"] for p in digest["data"]["projects"]] == ["alpha"]
        assert [a["slug"] for a in status["data"]["activity"]] == ["alpha"]
        assert status["data"]["enabled"] is True
