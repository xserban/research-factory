"""The weekly-update page (scope `week:YYYY-Www`) and the pending rule of `maintain-weekly`."""

from __future__ import annotations

from datetime import timedelta

import pytest

from factory.clock import FixedClock
from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.services import runner
from factory.services.context import Project
from factory.services.digest import digest_build, latest_recorded_digest, record_digest
from factory.services.pages import list_pages, read_page, record_page, weekly_update_pending

WEEK = "week:2026-W52"
BODY = "# Weekly update 2026-W52\n\nNothing new arrived this week."


def pending(project: Project) -> int:
    return runner.pending_units(project, "maintain-weekly")["maintain-weekly"]


def test_pending_follows_digest_and_page(project: Project, agent: Actor, clock: FixedClock) -> None:
    assert weekly_update_pending(project) == 0 and pending(project) == 0
    record_digest([project], digest_build([project]))
    assert pending(project) == 1
    payload, _ = record_page(project, agent, WEEK, "Week 52", BODY)
    assert payload.kind == "weekly-update"
    assert pending(project) == 0
    clock.advance(timedelta(days=7))
    record_digest([project], digest_build([project]))
    assert pending(project) == 1


def test_weekly_page_is_recorded_with_kind_and_blob(project: Project, agent: Actor) -> None:
    digest_id = record_digest([project], digest_build([project]))
    payload, _ = record_page(project, agent, WEEK, "Week 52", BODY)
    page = read_page(project, payload.page_id)
    assert page["kind"] == "weekly-update" and page["fingerprint"] == digest_id
    assert [i.page_id for i in list_pages(project)] == []
    [info] = list_pages(project, kinds=("weekly-update",))
    assert info.scope == WEEK and not info.stale
    record_digest([project], digest_build([project]))
    [later] = list_pages(project, kinds=("weekly-update",))
    assert later.stale


def test_weekly_page_needs_a_digest_and_digest_numbers(project: Project, agent: Actor) -> None:
    with pytest.raises(FactoryValidationError):
        record_page(project, agent, WEEK, "Week 52", BODY)
    record_digest([project], digest_build([project]))
    with pytest.raises(FactoryValidationError):
        record_page(project, agent, WEEK, "Week 52", "# Week\n\nThere are 7777 new papers.")
    with pytest.raises(FactoryValidationError):
        record_page(project, agent, WEEK, "Week 52", "# Week\n\nSee [[works/some-work]] here.")


def test_bad_week_scope_is_refused(project: Project, agent: Actor) -> None:
    record_digest([project], digest_build([project]))
    for scope in ("week:2026-W54", "week:2026-52", "week=2026-W52"):
        with pytest.raises(FactoryValidationError):
            record_page(project, agent, scope, "t", BODY)


def test_latest_recorded_digest_is_the_stored_one(project: Project) -> None:
    assert latest_recorded_digest(project) is None
    digest_id = record_digest([project], digest_build([project]))
    found = latest_recorded_digest(project)
    assert found is not None and found.digest_id == digest_id
    assert found.digest.projects[0].slug == project.paths.slug


def test_synthesis_page_count_leaves_weekly_notes_out(project: Project, agent: Actor) -> None:
    from sqlalchemy import text

    from factory.services.pages import SYNTHESIS_PAGE_COUNT_SQL

    record_digest([project], digest_build([project]))
    record_page(project, agent, WEEK, "Week 52", BODY)
    project.index.sync()
    with project.index.connect() as conn:
        assert conn.execute(text(SYNTHESIS_PAGE_COUNT_SQL)).scalar() == 0
        weekly = conn.execute(
            text("SELECT COUNT(*) FROM event_refs WHERE ref = :w"), {"w": WEEK}
        ).scalar()
    assert weekly == 1
