"""Maintenance decisions and the autopilot item events (slice 10, plan T8)."""

from __future__ import annotations

import threading

import pytest
from pydantic import ValidationError

from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.model.autopilot_items import ItemOutcome
from factory.model.decisions import DecisionItem, DecisionLevel, DecisionSuggested
from factory.model.maintenance import action_class, is_executable, runner_stage
from factory.model.screening import Channel
from factory.services import autopilot_items as ap
from factory.services import decisions as svc
from factory.services.context import Project

DEC = "dec_01JZ9Q3K5M7N8P0R2S4T6V8W0X"


def item(item_id: str, action: str | None, targets: tuple[str, ...] = ()) -> DecisionItem:
    return DecisionItem(item_id=item_id, text=f"do {item_id}", action=action, targets=targets)


ITEMS = (
    item("I01", "screen-backlog"),
    item("I02", "mine:m-technique-v3"),
    item("I03", "snowball-round"),
    item("I04", "feed-send", ("2401.01234",)),
    item("I05", "references-new"),
)


def suggest(project: Project, agent: Actor, items: tuple[DecisionItem, ...] = ITEMS) -> str:
    return svc.suggest(
        project, agent, DecisionLevel.MAINTENANCE, "setting", "Weekly upkeep.", items
    )


def refused(exc: pytest.ExceptionInfo[FactoryValidationError]) -> list[tuple[str, str]]:
    return [(i.field, i.reason) for i in exc.value.issues]


def make(level: DecisionLevel, *items: DecisionItem) -> DecisionSuggested:
    return DecisionSuggested(
        decision_id=DEC, level=level, subject="setting", explanation="x", items=items
    )


# --- model ----------------------------------------------------------------------------------


def test_maintenance_needs_an_action() -> None:
    with pytest.raises(ValidationError, match="needs an action"):
        make(DecisionLevel.MAINTENANCE, item("I01", None))


def test_other_levels_forbid_action_and_targets() -> None:
    with pytest.raises(ValidationError, match="maintenance items only"):
        make(DecisionLevel.PLAN, item("I01", "screen-backlog"))
    with pytest.raises(ValidationError, match="maintenance items only"):
        make(DecisionLevel.PLAN, item("I01", None, ("2401.01234",)))
    make(DecisionLevel.PLAN, item("I01", None))  # an old-style item stays valid


def test_targets_only_for_feed_send() -> None:
    with pytest.raises(ValidationError, match="feed-send"):
        make(DecisionLevel.MAINTENANCE, item("I01", "feed-send"))
    with pytest.raises(ValidationError, match="feed-send"):
        make(DecisionLevel.MAINTENANCE, item("I01", "screen-backlog", ("2401.01234",)))
    with pytest.raises(ValidationError):
        make(DecisionLevel.MAINTENANCE, item("I01", "feed-send", ("not an entry",)))


@pytest.mark.parametrize(
    "bad", ["mine:", "mine:Bad", "mine:a_b", "run-everything", "mine:m-a--b", "mine:x-1"]
)
def test_bad_actions_are_refused(bad: str) -> None:
    with pytest.raises(ValidationError):
        make(DecisionLevel.MAINTENANCE, item("I01", bad))


def test_action_classes() -> None:
    assert action_class("screen-backlog") == "run"
    assert action_class("extract-new") == "run"
    assert action_class("mine:m-x-1") == "run"
    assert action_class("references-new") == "deterministic"
    assert action_class("watch-full-replay") == "link"
    for kind in ("feed-send", "snowball-round", "protocol-amend", "notice-assess"):
        assert action_class(kind) == "link"
        assert not is_executable(kind)
    assert runner_stage("screen-backlog") == "screen"
    assert runner_stage("extract-new") == "extract"
    assert runner_stage("mine:m-x-1") == "mine:m-x-1"
    assert runner_stage("references-new") is None
    with pytest.raises(ValueError):
        action_class("nope")


# --- selection rules unchanged --------------------------------------------------------------


def test_an_agent_cannot_select_a_maintenance_decision(project: Project, agent: Actor) -> None:
    decision_id = suggest(project, agent)
    with pytest.raises(FactoryValidationError) as err:
        svc.select(project, agent, decision_id, ["I01"], [], "", Channel.CLI)
    assert ("actor", "only a human selects") in refused(err)
    assert ap.pending_items(project) == []


def test_a_human_cannot_suggest(project: Project, human: Actor) -> None:
    with pytest.raises(FactoryValidationError):
        suggest(project, human)


# --- service ----------------------------------------------------------------------------------


def chosen(project: Project, agent: Actor, human: Actor, *ids: str) -> str:
    decision_id = suggest(project, agent)
    svc.select(project, human, decision_id, list(ids), [], "", Channel.CLI)
    return decision_id


def test_pending_lists_only_selected_items(project: Project, agent: Actor, human: Actor) -> None:
    decision_id = chosen(project, agent, human, "I01", "I03")
    got = ap.pending_items(project)
    assert [(s.item_id, s.action_class, s.status) for s in got] == [
        ("I01", "run", "pending"),
        ("I03", "link", "pending"),
    ]
    assert all(s.decision_id == decision_id and s.selected for s in got)


def test_start_and_finish_flow(project: Project, agent: Actor, human: Actor) -> None:
    decision_id = chosen(project, agent, human, "I01", "I05")
    started = ap.record_item_started(project, decision_id=decision_id, item_id="I01", run_id="r1")
    state = ap.item_state(project, decision_id, "I01")
    assert (state.status, state.run_id, state.started_event) == ("started", "r1", started)
    view = svc.view_decision(project, decision_id)
    assert view.selection is not None
    assert state.selection_event_id == view.selection.event_id
    assert [s.item_id for s in ap.pending_items(project)] == ["I01", "I05"]  # started: pending
    ap.record_item_finished(
        project,
        decision_id=decision_id,
        item_id="I01",
        outcome="complete",
        run_id="r1",
        detail="ok",
    )
    done = ap.item_state(project, decision_id, "I01")
    assert (done.status, done.outcome, done.detail) == ("finished", "complete", "ok")
    assert [s.item_id for s in ap.pending_items(project)] == ["I05"]


def test_link_kinds_are_linked_never_started(project: Project, agent: Actor, human: Actor) -> None:
    decision_id = chosen(project, agent, human, "I03", "I04")
    for item_id in ("I03", "I04"):
        with pytest.raises(FactoryValidationError) as err:
            ap.record_item_started(project, decision_id=decision_id, item_id=item_id, run_id=None)
        assert "human act" in refused(err)[0][1]
        ap.record_item_finished(project, decision_id=decision_id, item_id=item_id, outcome="linked")
        assert ap.item_state(project, decision_id, item_id).outcome == "linked"
    assert ap.pending_items(project) == []


def test_refusals_write_nothing(project: Project, agent: Actor, human: Actor) -> None:
    decision_id = chosen(project, agent, human, "I01", "I03")
    other = svc.suggest(project, agent, DecisionLevel.PLAN, "setting", "p", (item("I01", None),))
    before = project.index.last_event_id()

    def bad(**kw: object) -> None:
        with pytest.raises(FactoryValidationError):
            ap.record_item_started(project, **kw)  # type: ignore[arg-type]

    bad(decision_id="dec_01JZ9Q3K5M7N8P0R2S4T6V8W0Z", item_id="I01", run_id=None)
    bad(decision_id=decision_id, item_id="I99", run_id=None)
    bad(decision_id=other, item_id="I01", run_id=None)  # not maintenance
    bad(decision_id=decision_id, item_id="I02", run_id=None)  # not selected
    # finishing: without a start, linked on a run kind, not selected
    outcomes: tuple[ItemOutcome, ...] = ("complete", "failed", "skipped", "linked")
    for outcome in outcomes:
        with pytest.raises(FactoryValidationError):
            ap.record_item_finished(
                project,
                decision_id=decision_id,
                item_id="I01",
                outcome=outcome,
            )
    with pytest.raises(FactoryValidationError):
        ap.record_item_finished(project, decision_id=decision_id, item_id="I02", outcome="linked")
    assert project.index.last_event_id() == before


def test_start_and_finish_are_once_only(project: Project, agent: Actor, human: Actor) -> None:
    decision_id = chosen(project, agent, human, "I01")
    ap.record_item_started(project, decision_id=decision_id, item_id="I01", run_id=None)
    with pytest.raises(FactoryValidationError):
        ap.record_item_started(project, decision_id=decision_id, item_id="I01", run_id=None)
    ap.record_item_finished(project, decision_id=decision_id, item_id="I01", outcome="failed")
    with pytest.raises(FactoryValidationError):
        ap.record_item_finished(project, decision_id=decision_id, item_id="I01", outcome="complete")


def test_concurrent_starts_write_one_event(project: Project, agent: Actor, human: Actor) -> None:
    decision_id = chosen(project, agent, human, "I01")
    results: list[str] = []
    barrier = threading.Barrier(2)

    def go() -> None:
        barrier.wait()
        try:
            ap.record_item_started(project, decision_id=decision_id, item_id="I01", run_id=None)
            results.append("ok")
        except FactoryValidationError:
            results.append("refused")

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["ok", "refused"]


def test_superseded_decision_leaves_pending(project: Project, agent: Actor, human: Actor) -> None:
    # A selected plan may not be superseded (its ticks would vanish): the suggestion is refused
    decision_id = chosen(project, agent, human, "I01")
    with pytest.raises(FactoryValidationError):
        svc.suggest(
            project,
            agent,
            DecisionLevel.MAINTENANCE,
            "setting",
            "again",
            ITEMS,
            supersedes=decision_id,
        )
    assert [s.item_id for s in ap.pending_items(project)] == ["I01"]
    # An unselected plan that is superseded has nothing pending and cannot be started
    first = svc.suggest(project, agent, DecisionLevel.MAINTENANCE, "setting", "plan", ITEMS)
    svc.suggest(
        project, agent, DecisionLevel.MAINTENANCE, "setting", "newer", ITEMS, supersedes=first
    )
    assert [s.decision_id for s in ap.pending_items(project)] == [decision_id]
    with pytest.raises(FactoryValidationError):
        ap.record_item_started(project, decision_id=first, item_id="I01", run_id=None)


def test_rebuild_reproduces_the_items(project: Project, agent: Actor, human: Actor) -> None:
    decision_id = chosen(project, agent, human, "I01", "I03")
    ap.record_item_started(project, decision_id=decision_id, item_id="I01", run_id="r")
    ap.record_item_finished(project, decision_id=decision_id, item_id="I01", outcome="complete")
    ap.record_item_finished(project, decision_id=decision_id, item_id="I03", outcome="linked")
    before = [ap.item_state(project, decision_id, i) for i in ("I01", "I03")]
    project.index.rebuild()
    after = [ap.item_state(project, decision_id, i) for i in ("I01", "I03")]
    assert before == after
    assert ap.pending_items(project) == []


def test_a_hand_written_event_failing_a_guard_changes_nothing(
    project: Project, agent: Actor, human: Actor
) -> None:
    from factory.model.autopilot_items import AutopilotItemStarted

    decision_id = chosen(project, agent, human, "I01")
    wrong_sel = AutopilotItemStarted(
        decision_id=decision_id, item_id="I01", action="screen-backlog", selection_event_id="x"
    )
    selection = svc.view_decision(project, decision_id).selection
    assert selection is not None
    right_sel = wrong_sel.model_copy(update={"selection_event_id": selection.event_id})
    project.record(
        [project.events.make("autopilot.item_started", wrong_sel, project.system_actor())]
    )
    project.record([project.events.make("autopilot.item_started", right_sel, human)])  # not system
    assert ap.item_state(project, decision_id, "I01").status == "pending"
    project.index.rebuild()
    assert ap.item_state(project, decision_id, "I01").status == "pending"


def test_action_link_points_to_the_page_of_the_act() -> None:
    from factory.model.maintenance import action_link

    assert action_link("demo", "protocol-amend") == "/p/demo/ui/protocol.html"
    assert action_link("demo", "notice-assess") == "/p/demo/ui/living.html"
    assert action_link("demo", "watch-full-replay") == "/p/demo/ui/living.html"
    assert action_link("demo", "feed-send") == "/feed/"
    assert action_link("demo", "screen-backlog") == "/p/demo/ui/"
