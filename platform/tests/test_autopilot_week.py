"""The hub's "This week" read model and the maintenance select act (slice 10, plan T12)."""

from __future__ import annotations

import pytest

from factory.clock import FixedClock
from factory.errors import FactoryValidationError, ValidationIssue
from factory.events.envelope import Actor
from factory.model.decisions import DecisionItem, DecisionLevel
from factory.services import autopilot_items as ap
from factory.services import autopilot_week as aw
from factory.services import decisions as svc
from factory.services import feed as feed_service
from factory.services.context import Project
from factory.services.digest import digest_build, record_digest
from factory.services.pages import record_page


def _item(item_id: str, action: str, targets: tuple[str, ...] = ()) -> DecisionItem:
    return DecisionItem(item_id=item_id, text=f"do {item_id}", action=action, targets=targets)


ITEMS = (
    _item("I01", "screen-backlog"),
    _item("I02", "feed-send", ("2401.00001", "2401.00002", "2401.00003")),
    _item("I03", "protocol-amend"),
)


def _plan(project: Project, agent: Actor, supersedes: str | None = None) -> str:
    return svc.suggest(
        project, agent, DecisionLevel.MAINTENANCE, "setting", "Weekly upkeep.", ITEMS, supersedes
    )


def _refused(exc: pytest.ExceptionInfo[FactoryValidationError]) -> list[tuple[str, str]]:
    return [(i.field, i.reason) for i in exc.value.issues]


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    def fake(project: Project, actor: Actor, entry_id: str, **_: object) -> str:
        if entry_id.endswith("2"):
            raise FactoryValidationError([ValidationIssue("entry_id", "held")])
        if entry_id.endswith("3"):
            raise FactoryValidationError([ValidationIssue("entry_id", "already-sent")])
        calls.append(entry_id)
        return "itm_x"

    monkeypatch.setattr(feed_service, "send", fake)
    return calls


# --- the select act ----------------------------------------------------------------------------


def test_feed_send_item_sends_each_target_and_closes_as_linked(
    project: Project, agent: Actor, human: Actor, sent: list[str]
) -> None:
    did = _plan(project, agent)
    out = aw.select_plan(project, human, did, ["I02"])
    assert sent == ["2401.00001"]
    [one] = out["sends"]
    assert one["sent"] == ["2401.00001"]
    assert one["refused"] == {"2401.00002": "held", "2401.00003": "already-sent"}
    state = ap.item_state(project, did, "I02")
    assert (state.status, state.outcome) == ("finished", "linked")
    assert state.detail is not None and "sent 1" in state.detail and "held" in state.detail
    assert [s.item_id for s in ap.pending_items(project)] == []


def test_other_items_are_selected_but_not_executed(
    project: Project, agent: Actor, human: Actor, sent: list[str]
) -> None:
    did = _plan(project, agent)
    out = aw.select_plan(project, human, did, ["I01", "I03"], note="ok")
    assert out["sends"] == [] and sent == []
    assert [(s.item_id, s.status) for s in ap.pending_items(project)] == [
        ("I01", "pending"),
        ("I03", "pending"),
    ]


def test_empty_selection_needs_a_note(project: Project, agent: Actor, human: Actor) -> None:
    did = _plan(project, agent)
    with pytest.raises(FactoryValidationError):
        aw.select_plan(project, human, did, [])
    assert project.index.last_event_id() is not None
    aw.select_plan(project, human, did, [], note="none this week")
    assert ap.pending_items(project) == []


def test_refusals_write_nothing(
    project: Project, agent: Actor, human: Actor, sent: list[str]
) -> None:
    did = _plan(project, agent)
    plan_level = svc.suggest(
        project, agent, DecisionLevel.PLAN, "setting", "p", (DecisionItem(item_id="I01", text="x"),)
    )
    before = project.index.last_event_id()
    cases: list[tuple[Actor, str, list[str], str]] = [
        (human, "dec_01JZ9Q3K5M7N8P0R2S4T6V8W0Z", ["I01"], "decision_id"),
        (human, plan_level, ["I01"], "decision_id"),
        (human, did, ["I99"], "selected.0"),
        (agent, did, ["I01"], "actor"),
    ]
    for who, d, ids, field in cases:
        with pytest.raises(FactoryValidationError) as err:
            aw.select_plan(project, who, d, ids)
        assert field in [f for f, _ in _refused(err)]
    assert project.index.last_event_id() == before and sent == []


def test_already_selected_and_superseded_are_refused(
    project: Project, agent: Actor, human: Actor, sent: list[str]
) -> None:
    first = _plan(project, agent)
    second = _plan(project, agent, supersedes=first)
    with pytest.raises(FactoryValidationError) as err:
        aw.select_plan(project, human, first, ["I01"])
    assert "superseded" in _refused(err)[0][1]
    aw.select_plan(project, human, second, ["I01"])
    before = project.index.last_event_id()
    with pytest.raises(FactoryValidationError) as again:
        aw.select_plan(project, human, second, ["I03"])
    assert _refused(again) == [("decision_id", "already selected")]
    assert project.index.last_event_id() == before


def test_parse_select_body() -> None:
    ok = aw.parse_select_body({"project": "a", "decision_id": "d", "selected": ["I01"]})
    assert ok[:4] == ("a", "d", ["I01"], "") and ok[4] == []
    bad = aw.parse_select_body({"selected": "I01", "note": 3, "extra": 1})
    fields = {i.field for i in bad[4]}
    assert fields == {"project", "decision_id", "selected", "note", "extra"}


# --- the read model ----------------------------------------------------------------------------


def test_project_week_lists_open_plan_then_the_last_selected(
    project: Project, agent: Actor, human: Actor, sent: list[str]
) -> None:
    week = "2026-W52"
    empty = aw.project_week(project, [], week=week)
    assert empty["note"] is None and empty["open_plan"] is None and empty["last_plan"] is None
    assert empty["runs"] == {"count": 0, "failed": 0, "cost_usd": 0.0, "unpriced": 0}
    did = _plan(project, agent)
    got = aw.project_week(project, [], week=week)
    plan = got["open_plan"]
    assert plan["decision_id"] == did and got["last_plan"] is None
    by_id = {i["item_id"]: i for i in plan["items"]}
    assert by_id["I02"]["targets"] == ["2401.00001", "2401.00002", "2401.00003"]
    assert by_id["I02"]["action_class"] == "link" and by_id["I01"]["action_class"] == "run"
    aw.select_plan(project, human, did, ["I01", "I02"])
    after = aw.project_week(project, [], week=week)
    assert after["open_plan"] is None
    states = {i["item_id"]: (i["state"], i["outcome"]) for i in after["last_plan"]["items"]}
    assert states == {"I01": ("pending", None), "I02": ("finished", "linked")}


def test_project_week_carries_the_latest_weekly_note(
    project: Project, agent: Actor, clock: FixedClock
) -> None:
    record_digest([project], digest_build([project]))
    record_page(project, agent, "week:2026-W52", "Week 52", "# Week 52\n\nNothing new arrived.")
    note = aw.project_week(project, [], week="2026-W52")["note"]
    assert note["title"] == "Week 52" and note["week"] == "2026-W52"
    assert "Nothing new arrived." in note["body"]


def test_week_days_are_the_local_iso_week(clock: FixedClock) -> None:
    week, days = aw.week_days(clock)
    assert len(days) == 7 and week[4:6] == "-W"
