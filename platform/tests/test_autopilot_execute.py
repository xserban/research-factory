"""`autopilot execute` (slice 10, plan T11): one selected maintenance item per call, once."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from factory.cli.main import app
from factory.config import Settings
from factory.errors import FactoryValidationError, ValidationIssue
from factory.events.envelope import Actor
from factory.model.decisions import DecisionItem, DecisionLevel
from factory.model.screening import Channel
from factory.services import autopilot_execute as ex
from factory.services import autopilot_items as ap
from factory.services import autopilot_settings as aps
from factory.services import decisions as svc
from factory.services import pipeline, runner
from factory.services.context import Project
from tests.cli_helpers import _env
from tests.helpers import SESSION

cli = CliRunner()


def _item(item_id: str, action: str) -> DecisionItem:
    return DecisionItem(item_id=item_id, text=f"do {item_id}", action=action)


ITEMS = (
    _item("I01", "screen-backlog"),
    _item("I02", "snowball-round"),
    _item("I03", "references-new"),
    _item("I04", "watch-full-replay"),
    _item("I05", "extract-new"),
)


def chosen(project: Project, agent: Actor, human: Actor, *ids: str) -> str:
    decision_id = svc.suggest(
        project, agent, DecisionLevel.MAINTENANCE, "setting", "Upkeep.", ITEMS
    )
    svc.select(project, human, decision_id, list(ids), [], "", Channel.CLI)
    return decision_id


@pytest.fixture
def fake_runs(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """A runner that launches nothing: `start_run` hands out ids, outcomes are scripted."""
    state: dict[str, object] = {"started": [], "outcomes": {}, "refuse": None}

    def start_run(project: Project, stage: str, *, unit_cap: int | None = None) -> str:
        if state["refuse"]:
            raise FactoryValidationError([ValidationIssue("stage", "no unit")])
        run_id = f"run_{len(state['started'])}"  # type: ignore[arg-type]
        state["started"].append((stage, unit_cap, run_id))  # type: ignore[attr-defined]
        return run_id

    monkeypatch.setattr(runner, "start_run", start_run)
    monkeypatch.setattr(runner, "has_open_run", lambda p: False)
    monkeypatch.setattr(runner, "run_status", lambda p, **k: [])
    monkeypatch.setattr(
        runner,
        "run_outcome",
        lambda p, r: state["outcomes"].get(r),  # type: ignore[attr-defined]
    )
    monkeypatch.setattr(pipeline, "pipeline_active", lambda p: False)
    return state


def test_run_item_starts_a_run_once(
    project: Project, agent: Actor, human: Actor, fake_runs: dict[str, object]
) -> None:
    dec = chosen(project, agent, human, "I01")
    first = ex.execute_next(project, unit_cap=7)
    assert (first.status, first.run_id, first.item_id) == ("started", "run_0", "I01")
    assert fake_runs["started"] == [("screen", 7, "run_0")]
    state = ap.item_state(project, dec, "I01")
    assert (state.status, state.run_id) == ("started", "run_0")
    # a second call neither restarts it nor finds another item
    assert ex.execute_next(project, unit_cap=7).status == "nothing"
    assert len(fake_runs["started"]) == 1


def test_reconcile_records_complete_and_failed(
    project: Project, agent: Actor, human: Actor, fake_runs: dict[str, object]
) -> None:
    dec = chosen(project, agent, human, "I01", "I05")
    assert ex.execute_next(project, unit_cap=3).run_id == "run_0"
    outcomes = fake_runs["outcomes"]
    assert ex.reconcile(project) == []  # the run is open
    outcomes["run_0"] = "complete"  # type: ignore[index]
    nxt = ex.execute_next(project, unit_cap=3)  # reconciles I01, then starts I05
    assert (nxt.item_id, nxt.run_id) == ("I05", "run_1")
    one = ap.item_state(project, dec, "I01")
    assert (one.status, one.outcome, one.run_id) == ("finished", "complete", "run_0")
    outcomes["run_1"] = "lost"  # type: ignore[index]
    assert ex.reconcile(project) == ["I05"]
    assert ap.item_state(project, dec, "I05").outcome == "failed"
    assert ex.reconcile(project) == []


def test_refused_start_is_skipped_with_reason(
    project: Project, agent: Actor, human: Actor, fake_runs: dict[str, object]
) -> None:
    dec = chosen(project, agent, human, "I01")
    fake_runs["refuse"] = True
    got = ex.execute_next(project, unit_cap=3)
    assert (got.status, got.outcome, got.reason) == ("skipped", "skipped", "stage: no unit")
    state = ap.item_state(project, dec, "I01")
    assert (state.status, state.outcome, state.run_id, state.detail) == (
        "finished",
        "skipped",
        None,
        "stage: no unit",
    )
    assert ex.execute_next(project, unit_cap=3).status == "nothing"


def test_link_item_is_closed_once_and_returns_the_link(
    project: Project, agent: Actor, human: Actor, fake_runs: dict[str, object]
) -> None:
    dec = chosen(project, agent, human, "I02")
    got = ex.execute_next(project, unit_cap=3)
    assert (got.status, got.link, got.outcome) == ("linked", "/p/demo/ui/protocol.html", "linked")
    assert ap.item_state(project, dec, "I02").outcome == "linked"
    assert ex.execute_next(project, unit_cap=3).status == "nothing"
    assert fake_runs["started"] == []


def test_full_replay_is_a_human_act_closed_as_linked(
    project: Project, agent: Actor, human: Actor, fake_runs: dict[str, object]
) -> None:
    dec = chosen(project, agent, human, "I04")
    got = ex.execute_next(project, unit_cap=3)
    assert (got.status, got.link) == ("linked", "/p/demo/ui/living.html")
    state = ap.item_state(project, dec, "I04")
    assert (state.status, state.outcome) == ("finished", "linked")
    assert ex.execute_next(project, unit_cap=3).status == "nothing"


def test_link_items_do_not_use_up_a_call(
    project: Project, agent: Actor, human: Actor, fake_runs: dict[str, object]
) -> None:
    dec = chosen(project, agent, human, "I02", "I04", "I05")
    got = ex.execute_next(project, unit_cap=3)
    # the human acts are all closed in the same call, and the run item still starts
    assert got.status == "started" and got.item_id == "I05"
    assert got.linked == ("I02", "I04")
    assert ap.item_state(project, dec, "I02").outcome == "linked"
    assert [stage for stage, _, _ in fake_runs["started"]] == ["extract"]  # type: ignore[attr-defined]


def test_references_new_runs_as_the_system(
    project: Project,
    agent: Actor,
    human: Actor,
    fake_runs: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dec = chosen(project, agent, human, "I03")
    seen: list[tuple[str, list[str]]] = []

    import factory.services.document_read as dr
    import factory.services.references as refs

    monkeypatch.setattr(refs, "included_works", lambda p: {"w_1", "w_2"})
    monkeypatch.setattr(dr, "default_conversion", lambda p, w: object())
    monkeypatch.setattr(refs, "current_extraction", lambda p, w: None)

    def fake_extract(p: Project, actor: Actor, works: list[str], **kw: object) -> None:
        seen.append((actor.kind, works))

    monkeypatch.setattr(refs, "extract_references", fake_extract)
    got = ex.execute_next(project, unit_cap=1, lookup=lambda: {})
    assert (got.status, got.outcome) == ("done", "complete")
    assert seen == [("system", ["w_1"])]  # capped at one work
    assert ap.item_state(project, dec, "I03").status == "finished"
    assert ex.execute_next(project, unit_cap=1).status == "nothing"


def test_references_new_failure_is_recorded(
    project: Project,
    agent: Actor,
    human: Actor,
    fake_runs: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dec = chosen(project, agent, human, "I03")
    import factory.services.references as refs

    def boom(p: Project) -> set[str]:
        raise RuntimeError("index gone")

    monkeypatch.setattr(refs, "included_works", boom)
    got = ex.execute_next(project, unit_cap=1, lookup=lambda: {})
    assert (got.status, got.outcome) == ("done", "failed")
    assert ap.item_state(project, dec, "I03").detail == "RuntimeError: index gone"


def test_references_new_with_nothing_to_do_is_skipped(
    project: Project, agent: Actor, human: Actor, fake_runs: dict[str, object]
) -> None:
    chosen(project, agent, human, "I03")
    got = ex.execute_next(project, unit_cap=1, lookup=lambda: {})
    assert (got.status, got.outcome) == ("skipped", "skipped")


@pytest.mark.parametrize("holder", ["run", "pipeline"])
def test_a_held_project_refuses_and_writes_nothing(
    project: Project,
    agent: Actor,
    human: Actor,
    fake_runs: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
    holder: str,
) -> None:
    dec = chosen(project, agent, human, "I01")
    if holder == "run":
        monkeypatch.setattr(runner, "has_open_run", lambda p: True)
    else:
        monkeypatch.setattr(pipeline, "pipeline_active", lambda p: True)
    got = ex.execute_next(project, unit_cap=3)
    assert got.status == "refused" and got.reason
    assert fake_runs["started"] == []
    assert ap.item_state(project, dec, "I01").status == "pending"


def test_nothing_pending(project: Project, fake_runs: dict[str, object]) -> None:
    assert ex.execute_next(project, unit_cap=3).status == "nothing"


def test_order_is_decision_then_item(
    project: Project, agent: Actor, human: Actor, fake_runs: dict[str, object]
) -> None:
    chosen(project, agent, human, "I05", "I01")
    assert ex.execute_next(project, unit_cap=3).item_id == "I01"


# --- CLI ----------------------------------------------------------------------------------


def _cli(settings: Settings, *args: str):  # type: ignore[no-untyped-def]
    return cli.invoke(
        app, ["--project", "demo", "autopilot", "execute", *args], env=_env(settings.root)
    )


def _activate(settings: Settings, clock: object) -> None:
    human = Actor(kind="human", id="obd", user="obd", session=SESSION)
    aps.configure(settings, human, clock=clock, enabled=True, projects=("demo",))  # type: ignore[arg-type]


def test_cli_inactive_project_is_refused(
    settings: Settings, project: Project, agent: Actor, human: Actor, fake_runs: dict[str, object]
) -> None:
    dec = chosen(project, agent, human, "I01")
    result = _cli(settings)
    assert result.exit_code == 2
    assert "not an active" in result.output
    assert ap.item_state(project, dec, "I01").status == "pending"


def test_cli_exit_codes(
    settings: Settings,
    clock: object,
    project: Project,
    agent: Actor,
    human: Actor,
    fake_runs: dict[str, object],
) -> None:
    _activate(settings, clock)
    chosen(project, agent, human, "I01", "I02")
    first = _cli(settings, "--json")
    assert first.exit_code == 0, first.output
    data = json.loads(first.output)
    assert data["status"] == "started" and data["linked"] == ["I02"]  # closed in the same call
    fake_runs["outcomes"]["run_0"] = "complete"  # type: ignore[index]
    third = _cli(settings)
    assert third.exit_code == 5
    assert third.output.startswith("nothing")


def test_cli_held_project_exits_2(
    settings: Settings,
    clock: object,
    project: Project,
    agent: Actor,
    human: Actor,
    fake_runs: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _activate(settings, clock)
    chosen(project, agent, human, "I01")
    monkeypatch.setattr(runner, "has_open_run", lambda p: True)
    assert _cli(settings).exit_code == 2


# --- review fixes -------------------------------------------------------------------------


def test_a_transient_start_refusal_writes_nothing_and_is_retried(
    project: Project,
    agent: Actor,
    human: Actor,
    fake_runs: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dec = chosen(project, agent, human, "I01")

    def no_claude(project: Project, stage: str, *, unit_cap: int | None = None) -> str:
        raise FactoryValidationError([ValidationIssue("claude", "not on PATH")])

    monkeypatch.setattr(runner, "start_run", no_claude)
    got = ex.execute_next(project, unit_cap=3)
    assert got.status == "refused" and "claude" in (got.reason or "")
    assert ap.item_state(project, dec, "I01").status == "pending"


def _view(run_id: str, stage: str, started_at: str) -> runner.RunView:
    return runner.RunView(
        run_id=run_id,
        stage=stage,
        model="m",
        unit_cap=3,
        started_at=started_at,
        status="running",
        exit_status=None,
        counts_before={},
        counts_after=None,
    )


def test_an_unrecorded_run_is_adopted_not_started_again(
    project: Project,
    agent: Actor,
    human: Actor,
    fake_runs: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dec = chosen(project, agent, human, "I01")
    views = [
        _view("run_old", "screen", "2000-01-01T00:00:00+00:00"),  # before the selection
        _view("run_x", "extract", "2099-01-01T00:00:00+00:00"),  # another stage
        _view("run_orphan", "screen", "2099-01-01T00:00:00+00:00"),
    ]
    monkeypatch.setattr(runner, "run_status", lambda p, **k: views)
    got = ex.execute_next(project, unit_cap=3)
    assert (got.status, got.run_id) == ("started", "run_orphan")
    assert fake_runs["started"] == []
    assert ap.item_state(project, dec, "I01").run_id == "run_orphan"


def test_reconcile_closes_a_started_item_whose_decision_was_reselected(
    project: Project, agent: Actor, human: Actor, fake_runs: dict[str, object]
) -> None:
    dec = chosen(project, agent, human, "I01")
    assert ex.execute_next(project, unit_cap=3).status == "started"
    # the researcher selects again without I01 while its run is going
    svc.select(project, human, dec, ["I05"], [], "", Channel.CLI)
    fake_runs["outcomes"]["run_0"] = "complete"  # type: ignore[index]
    assert ex.reconcile(project) == ["I01"]
    assert ap.item_state(project, dec, "I01").outcome == "complete"


def test_a_selected_maintenance_plan_cannot_be_superseded(
    project: Project, agent: Actor, human: Actor
) -> None:
    dec = chosen(project, agent, human, "I01")
    with pytest.raises(FactoryValidationError):
        svc.suggest(
            project, agent, DecisionLevel.MAINTENANCE, "setting", "Again.", ITEMS, supersedes=dec
        )


def test_cli_refuses_when_the_budget_is_spent(
    settings: Settings,
    clock: object,
    project: Project,
    agent: Actor,
    human: Actor,
    fake_runs: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from factory.services import autopilot as autopilot_service

    _activate(settings, clock)
    dec = chosen(project, agent, human, "I01")
    spent = autopilot_service.budget(settings, clock=clock).model_copy(  # type: ignore[arg-type]
        update={"exhausted": True, "remaining_usd": 0.0}
    )
    monkeypatch.setattr(autopilot_service, "budget", lambda *a, **k: spent)
    result = _cli(settings)
    assert result.exit_code == 3
    assert ap.item_state(project, dec, "I01").status == "pending"


def test_a_run_stopped_at_the_usage_limit_is_not_complete(
    project: Project,
    agent: Actor,
    human: Actor,
    fake_runs: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from factory.services import usage_limit

    dec = chosen(project, agent, human, "I01")
    assert ex.execute_next(project, unit_cap=3).status == "started"
    fake_runs["outcomes"]["run_0"] = "complete"  # type: ignore[index]
    monkeypatch.setattr(runner, "pending_units", lambda p, stage: {"screen": 4})
    monkeypatch.setattr(usage_limit, "limit_stop", lambda p, r, stage_pending: object())
    assert ex.reconcile(project) == ["I01"]
    state = ap.item_state(project, dec, "I01")
    assert state.outcome == "failed" and "usage limit" in (state.detail or "")


def test_fetch_promoted_runs_as_the_system_for_any_route(
    project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    from factory.services import autopilot as autopilot_service

    seen: dict[str, object] = {}

    def fake_fetch(p: Project, **kw: object) -> object:
        seen.update(kw)
        return "summary"

    monkeypatch.setattr(autopilot_service, "fetch_fulltext", fake_fetch)
    assert autopilot_service.fetch_promoted(project, limit=7) == "summary"
    actor = seen["actor"]
    assert actor.kind == "system"  # type: ignore[attr-defined]
    assert seen["limit"] == 7 and "work_ids" not in seen  # every promoted work, not feed-only


def test_cli_fetch_refuses_an_inactive_project(settings: Settings, project: Project) -> None:
    result = cli.invoke(app, ["--project", "demo", "autopilot", "fetch"], env=_env(settings.root))
    assert result.exit_code == 2 and "not an active" in result.output
