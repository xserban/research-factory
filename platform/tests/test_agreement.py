"""Agreement, κ per criterion, human resolution and final outcomes (R-36, R-38, ruling 1).

The seed split is drawn at random by the probe, so the calibration set and hence the number of
ordinary works vary between runs. Every test therefore assigns the first four ordinary works their
designed roles and lets any further ordinary works agree as include.
"""

from typing import cast

import pytest

from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.model.protocol import ScreeningPlan, ScreeningStage, UnscreenedTolerance
from factory.model.screening import Channel, Framing, PassJoined, PassLabel, ScreeningPhase, Verdict
from factory.services.agreement import (
    Outcome,
    final_outcomes,
    passes_settled,
    resolve_disagreement,
    screen_agreement,
)
from factory.services.calibration import calibration_items, label_calibration
from factory.services.context import Project
from factory.services.protocol import ProtocolVersion
from factory.services.screening import (
    INSTRUCTIONS,
    ScreenBatchContent,
    _extend_sample,
    join_pass,
    open_pass,
    pass_b_sample,
)
from factory.services.screening_stats import cohen_kappa
from factory.services.search import list_works
from factory.services.tasks import TaskSpec, create_tasks
from tests.helpers import SourcesFor, _of_type, _setup
from tests.screening_helpers import _decide, _draw, _events, _late


def _ready(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    *,
    dual_sample: float = 0.5,
) -> str:
    """A nine-work corpus, its calibration set, and both passes opened."""
    protocol_id = _setup(
        project, agent, human, mock_sources, dual_sample=dual_sample, random_works=0
    )
    _draw(project)
    open_pass(project, agent, PassLabel.A)
    open_pass(project, agent, PassLabel.B)
    return protocol_id


def _ordinary(project: Project) -> list[str]:
    """The works both passes are asked about: every work outside the calibration set, sorted."""
    calibration = set(calibration_items(project))
    ordinary = sorted(work.id for work in list_works(project) if work.id not in calibration)
    assert len(ordinary) >= 4
    return ordinary


def _b_queue(project: Project) -> set[str]:
    """The ordinary works of pass B: its recorded sample, less the calibration works."""
    [opened] = [
        e for e in _of_type(project, "screening.pass_opened") if e.payload["pass_label"] == "B"
    ]
    sample = opened.payload["sample"]
    ordinary = set(_ordinary(project))
    if sample is None:
        return ordinary
    return ordinary & set(cast(list[str], sample))


def _decide_four(project: Project, agent: Actor, protocol_id: str) -> tuple[str, str, str, str]:
    """Roles for the first four ordinary works, and agreed include for any others:

    w1 agreed include; w2 agreed exclusion under different criteria; w3 an outcome disagreement;
    w4 an `unsure` in pass A."""
    w1, w2, w3, w4, *rest = _ordinary(project)
    _decide(project, agent, w1, "A", "screening", "include", None, protocol_id)
    _decide(project, agent, w1, "B", "screening", "include", None, protocol_id)
    _decide(project, agent, w2, "A", "screening", "exclude", "EX01", protocol_id)
    _decide(project, agent, w2, "B", "screening", "exclude", "EX02", protocol_id)
    _decide(project, agent, w3, "A", "screening", "include", None, protocol_id)
    _decide(project, agent, w3, "B", "screening", "exclude", "EX01", protocol_id)
    _decide(project, agent, w4, "A", "screening", "unsure", None, protocol_id)
    _decide(project, agent, w4, "B", "screening", "include", None, protocol_id)
    for work in rest:
        _decide(project, agent, work, "A", "screening", "include", None, protocol_id)
        _decide(project, agent, work, "B", "screening", "include", None, protocol_id)
    return w1, w2, w3, w4


def _fields(exc: pytest.ExceptionInfo[FactoryValidationError]) -> list[str]:
    return [issue.field for issue in exc.value.issues]


def _reasons(exc: pytest.ExceptionInfo[FactoryValidationError]) -> str:
    return " ".join(issue.reason for issue in exc.value.issues)


# --- Refusals: isolation of the passes (acceptance 8, ruling 1) ---


def test_agreement_refused_while_tasks_open(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _decide_four(project, agent, protocol_id)
    content = ScreenBatchContent(
        pass_label=PassLabel.A,
        framing=Framing.INCLUSION,
        instructions=INSTRUCTIONS[Framing.INCLUSION],
        protocol_id=protocol_id,
        criteria=[],
        worked_examples=[],
        records=[],
        phase=ScreeningPhase.SCREENING,
    )
    create_tasks(
        project, agent, [TaskSpec(kind="screen_a", content=content.model_dump(mode="json"))]
    )
    before = len(_events(project))

    with pytest.raises(FactoryValidationError) as exc:
        screen_agreement(project, agent)

    assert _fields(exc) == ["passes"]
    assert "task" in _reasons(exc)
    assert len(_events(project)) == before


def test_agreement_refused_while_works_unscreened(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    w1, *_ = _ordinary(project)
    _decide(project, agent, w1, "A", "screening", "include", None, protocol_id)

    with pytest.raises(FactoryValidationError) as exc:
        screen_agreement(project, agent)

    assert _fields(exc) == ["passes"]
    assert "still lack" in _reasons(exc)


def test_agreement_refused_when_passes_share_model(
    project: Project,
    agent: Actor,
    agent_other: Actor,
    human: Actor,
    mock_sources: SourcesFor,
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _decide_four(project, agent, protocol_id)
    join_pass(project, agent, PassLabel.A)
    # A different session, the same model. join_pass refuses it, so the join exists only in the log.
    joined = PassJoined(
        pass_label=PassLabel.B, session=agent_other.session, model=agent.model or ""
    )
    blob = project.blobs.put_json({"pass_label": "B"})
    project.record(
        [project.events.make("screening.pass_joined", joined, agent_other, input_blob=blob)]
    )

    with pytest.raises(FactoryValidationError) as exc:
        screen_agreement(project, agent)

    assert _fields(exc) == ["passes"]
    assert "model" in _reasons(exc)


def test_agreement_refused_when_passes_share_session(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _decide_four(project, agent, protocol_id)
    join_pass(project, agent, PassLabel.A)
    # The projection keeps one join per session, so the shared join exists only in the log.
    joined = PassJoined(pass_label=PassLabel.B, session=agent.session, model="claude-sonnet-5-0")
    blob = project.blobs.put_json({"pass_label": "B"})
    project.record([project.events.make("screening.pass_joined", joined, agent, input_blob=blob)])

    with pytest.raises(FactoryValidationError) as exc:
        screen_agreement(project, agent)

    assert _fields(exc) == ["passes"]
    assert "session" in _reasons(exc)


# --- Agreement, κ and disagreements ---


def test_kappa_and_disagreements_listed(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _, _, w3, w4 = _decide_four(project, agent, protocol_id)
    rest = len(_ordinary(project)) - 4
    before = len(_events(project))

    agreement = screen_agreement(project, agent)

    assert len(_events(project)) == before  # read-only
    assert agreement.n_dual == 4 + rest
    assert agreement.single_pass == []
    promoted = [(True, True), (False, False), (True, False), (False, True)]
    promoted += [(True, True)] * rest
    assert agreement.kappa == pytest.approx(cohen_kappa(promoted))
    assert [(d.work_id, d.reason) for d in agreement.disagreements] == [
        (w3, "outcome"),
        (w4, "unsure"),
    ]
    outcome_case = agreement.disagreements[0]
    assert outcome_case.a.verdict is Verdict.INCLUDE
    assert outcome_case.b.verdict is Verdict.EXCLUDE
    assert outcome_case.b.criterion == "EX01"
    assert [p.pass_label for p in agreement.passes] == [PassLabel.A, PassLabel.B]


def test_different_exclusion_criteria_agree_on_outcome(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    w1, w2, *rest = _ordinary(project)
    _decide(project, agent, w1, "A", "screening", "exclude", "EX01", protocol_id)
    _decide(project, agent, w1, "B", "screening", "exclude", "EX02", protocol_id)
    _decide(project, agent, w2, "A", "screening", "exclude", "EX02", protocol_id)
    _decide(project, agent, w2, "B", "screening", "exclude", "EX01", protocol_id)
    for work in rest:
        _decide(project, agent, work, "A", "screening", "include", None, protocol_id)
        _decide(project, agent, work, "B", "screening", "include", None, protocol_id)

    agreement = screen_agreement(project, agent)

    assert agreement.disagreements == []
    assert agreement.kappa == pytest.approx(1.0)
    per_criterion = [(True, False), (False, True)] + [(False, False)] * len(rest)
    assert agreement.kappa_by_criterion["EX01"] == pytest.approx(cohen_kappa(per_criterion))
    assert agreement.kappa_by_criterion["EX03"] is None


def test_below_floor_flagged_advisory_in_pilot(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _decide_four(project, agent, protocol_id)

    agreement = screen_agreement(project, agent)

    assert agreement.kappa_floor == pytest.approx(0.7)
    assert agreement.kappa is not None and agreement.kappa_floor is not None
    assert agreement.kappa < agreement.kappa_floor
    assert agreement.below_floor is True
    assert agreement.enforced is False


def test_single_pass_works_listed(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources, dual_sample=0.25)
    ordinary = _ordinary(project)
    queue_b = _b_queue(project)
    singles = sorted(set(ordinary) - queue_b)
    assert singles, "a sample below the whole corpus leaves single-pass works"
    for work in ordinary:
        _decide(project, agent, work, "A", "screening", "include", None, protocol_id)
    for work in queue_b:
        _decide(project, agent, work, "B", "screening", "include", None, protocol_id)

    agreement = screen_agreement(project, agent)

    assert agreement.single_pass == singles
    assert agreement.n_dual == len(queue_b)
    assert agreement.disagreements == []
    assert final_outcomes(project)[singles[0]] is Outcome.INCLUDED


def test_cannot_assess_rate_per_criterion(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    ordinary = _ordinary(project)
    _decide(project, agent, ordinary[0], "A", "screening", "cannot-assess", "EX01", protocol_id)
    for work in ordinary[1:]:
        _decide(project, agent, work, "A", "screening", "include", None, protocol_id)
    for work in ordinary:
        _decide(project, agent, work, "B", "screening", "include", None, protocol_id)

    agreement = screen_agreement(project, agent)

    decisions = 2 * len(ordinary)
    assert set(agreement.cannot_assess_rate) == {"IN01", "EX01", "EX02", "EX03"}
    assert agreement.cannot_assess_rate["EX01"] == pytest.approx(1 / decisions)
    assert agreement.cannot_assess_rate["EX02"] == 0.0
    assert agreement.cannot_assess_rate["IN01"] == 0.0


# --- Human resolution and final outcomes ---


def test_resolution_removes_disagreement_and_sets_outcome(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    w1, w2, w3, w4 = _decide_four(project, agent, protocol_id)
    assert final_outcomes(project)[w3] is Outcome.PENDING

    resolve_disagreement(project, human, w3, "include", None, "borderline", Channel.CLI)
    resolve_disagreement(project, human, w4, "exclude", "EX01", "topic one", Channel.CLI)

    assert screen_agreement(project, agent).disagreements == []
    outcomes = final_outcomes(project)
    assert outcomes[w1] is Outcome.INCLUDED
    assert outcomes[w2] is Outcome.EXCLUDED
    assert outcomes[w3] is Outcome.INCLUDED
    assert outcomes[w4] is Outcome.EXCLUDED


def test_resolution_only_for_unresolved_disagreement(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    w1, _, w3, _ = _decide_four(project, agent, protocol_id)
    resolve_disagreement(project, human, w3, "include", None, "borderline", Channel.CLI)
    before = len(_events(project))

    with pytest.raises(FactoryValidationError) as agreed:
        resolve_disagreement(project, human, w1, "include", None, "not needed", Channel.CLI)
    with pytest.raises(FactoryValidationError) as again:
        resolve_disagreement(project, human, w3, "exclude", None, "changed mind", Channel.CLI)

    assert _fields(agreed) == ["work_id"]
    assert _fields(again) == ["work_id"]
    assert len(_events(project)) == before


def test_resolution_exclusion_needs_current_ex_criterion(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _, _, w3, _ = _decide_four(project, agent, protocol_id)
    before = len(_events(project))

    with pytest.raises(FactoryValidationError) as missing:
        resolve_disagreement(project, human, w3, "exclude", None, "no criterion", Channel.CLI)
    with pytest.raises(FactoryValidationError) as unknown:
        resolve_disagreement(project, human, w3, "exclude", "EX09", "unknown", Channel.CLI)

    assert _fields(missing) == ["criterion"]
    assert _fields(unknown) == ["criterion"]
    assert len(_events(project)) == before


def test_resolution_requires_human_actor(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _, _, w3, _ = _decide_four(project, agent, protocol_id)
    before = len(_events(project))

    with pytest.raises(FactoryValidationError) as exc:
        resolve_disagreement(project, agent, w3, "include", None, "agent tries", Channel.CLI)

    assert _fields(exc) == ["actor"]
    assert len(_events(project)) == before


def test_resolution_over_mcp_refused_from_pass_session(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _, _, w3, _ = _decide_four(project, agent, protocol_id)
    join_pass(project, agent, PassLabel.A)
    before = len(_events(project))

    with pytest.raises(FactoryValidationError) as exc:
        resolve_disagreement(project, human, w3, "include", None, "relayed", Channel.MCP)

    assert _fields(exc) == ["channel"]
    assert len(_events(project)) == before


def test_single_pass_unsure_is_pending_until_resolved(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources, dual_sample=0.25)
    ordinary = _ordinary(project)
    queue_b = _b_queue(project)
    single = sorted(set(ordinary) - queue_b)[0]
    for work in ordinary:
        verdict = "unsure" if work == single else "include"
        _decide(project, agent, work, "A", "screening", verdict, None, protocol_id)
    for work in queue_b:
        _decide(project, agent, work, "B", "screening", "include", None, protocol_id)

    agreement = screen_agreement(project, agent)
    assert single in agreement.single_pass
    assert final_outcomes(project)[single] is Outcome.PENDING

    resolve_disagreement(project, human, single, "exclude", "EX02", "off topic", Channel.CLI)

    assert final_outcomes(project)[single] is Outcome.EXCLUDED


def test_title_abstract_cannot_assess_is_not_resolvable(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    """IDEA-49 opens cannot-assess works to resolution at full text only: at title/abstract
    such a work goes on to be read in full."""
    protocol_id = _ready(project, agent, human, mock_sources, dual_sample=0.25)
    ordinary = _ordinary(project)
    queue_b = _b_queue(project)
    single = sorted(set(ordinary) - queue_b)[0]
    for work in ordinary:
        verdict, criterion = ("cannot-assess", "EX01") if work == single else ("include", None)
        _decide(project, agent, work, "A", "screening", verdict, criterion, protocol_id)
    for work in queue_b:
        _decide(project, agent, work, "B", "screening", "include", None, protocol_id)

    assert final_outcomes(project)[single] is Outcome.INCLUDED
    with pytest.raises(FactoryValidationError) as exc:
        resolve_disagreement(project, human, single, "exclude", "EX01", "no", Channel.CLI)
    assert _fields(exc) == ["work_id"]


def test_calibration_labels_set_final_outcome(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    _ready(project, agent, human, mock_sources)
    items = calibration_items(project)
    label_calibration(project, human, items[0], "include", None, Channel.CLI)
    label_calibration(project, human, items[1], "exclude", "EX01", Channel.CLI)

    outcomes = final_outcomes(project)

    assert outcomes[items[0]] is Outcome.INCLUDED
    assert outcomes[items[1]] is Outcome.EXCLUDED
    assert outcomes[items[2]] is Outcome.PENDING
    assert outcomes[_ordinary(project)[0]] is Outcome.PENDING


def test_agreement_refused_before_pass_b_is_opened(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    _setup(project, agent, human, mock_sources, random_works=0)
    _draw(project)
    open_pass(project, agent, PassLabel.A)

    with pytest.raises(FactoryValidationError) as exc:
        screen_agreement(project, agent)

    assert _fields(exc) == ["passes"]
    assert "pass B has not been opened" in _reasons(exc)
    assert final_outcomes(project)[_ordinary(project)[0]] is Outcome.PENDING


def test_agreement_counts_extended_works_as_dual_coded(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    """An extended work both passes decide is dual-coded; a considered, undrawn work is not."""
    protocol_id = _ready(project, agent, human, mock_sources)
    _late(project, human, mock_sources, 1000, 40)
    project.index.sync()
    drawn = _extend_sample(project, agent, random_seed=3)
    assert drawn is not None
    event, added = drawn
    project.record([event])
    assert added
    considered = set(cast(list[str], event.payload["considered"]))
    assert considered - set(added)
    added_work = sorted(added)[0]
    single_work = sorted(considered - set(added))[0]
    queue = pass_b_sample(project)
    assert queue is not None
    for work in _ordinary(project):
        _decide(project, agent, work, "A", "screening", "include", None, protocol_id)
        if work in queue:
            _decide(project, agent, work, "B", "screening", "include", None, protocol_id)

    agreement = screen_agreement(project, agent)

    assert added_work not in agreement.single_pass
    assert single_work in agreement.single_pass


# --- Declared tolerance for unscreened pass A works (IDEA-46) ---


def _tolerant(monkeypatch: pytest.MonkeyPatch, tolerance: UnscreenedTolerance | None) -> None:
    import factory.services.agreement as module
    import factory.services.stages as stages

    real = stages.screening_plan

    def plan(protocol: ProtocolVersion, stage: ScreeningStage) -> ScreeningPlan:
        return real(protocol, stage).model_copy(update={"unscreened_tolerance": tolerance})

    monkeypatch.setattr(module, "screening_plan", plan)


def _leave_unscreened(project: Project, agent: Actor, protocol_id: str) -> str:
    """Decide every ordinary work in pass B and all but the last in pass A."""
    *others, last = _ordinary(project)
    for work in others:
        _decide(project, agent, work, "A", "screening", "include", None, protocol_id)
    for work in _b_queue(project):
        _decide(project, agent, work, "B", "screening", "include", None, protocol_id)
    return last


def test_unscreened_within_tolerance_is_reported_not_blocked(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    last = _leave_unscreened(project, agent, protocol_id)
    _tolerant(monkeypatch, UnscreenedTolerance())

    agreement = screen_agreement(project, agent)

    assert agreement.unscreened == [last]
    assert last not in final_outcomes(project) or final_outcomes(project)[last] is Outcome.PENDING
    assert passes_settled(project)


def test_unscreened_without_tolerance_still_blocks(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _leave_unscreened(project, agent, protocol_id)
    _tolerant(monkeypatch, None)

    with pytest.raises(FactoryValidationError) as exc:
        screen_agreement(project, agent)

    assert "still lack" in _reasons(exc)
    assert not passes_settled(project)


def test_unscreened_beyond_tolerance_blocks(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _leave_unscreened(project, agent, protocol_id)
    _tolerant(monkeypatch, UnscreenedTolerance(fewer_than=1, fraction=0))

    with pytest.raises(FactoryValidationError):
        screen_agreement(project, agent)


def test_tolerance_rule_and_dump() -> None:
    tolerance = UnscreenedTolerance()
    assert tolerance.allows(2, 1000) and not tolerance.allows(3, 100)
    assert tolerance.allows(10, 1000) and not tolerance.allows(11, 1000)
    plan = ScreeningPlan(passes=2, reviewers=())
    assert "unscreened_tolerance" not in plan.model_dump(mode="json")
    declared = plan.model_copy(update={"unscreened_tolerance": tolerance})
    assert declared.model_dump(mode="json")["unscreened_tolerance"] == {
        "fewer_than": 3,
        "fraction": 0.01,
    }


def test_tolerated_unscreened_work_is_reported_in_the_flow(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from factory.cli.render import prisma_markdown
    from factory.exports.prisma_svg import prisma_svg
    from factory.services.methods import methods_report, render_methods
    from factory.services.prisma import prisma_flow

    protocol_id = _ready(project, agent, human, mock_sources)
    last = _leave_unscreened(project, agent, protocol_id)

    undeclared = prisma_flow(project)
    assert undeclared.unscreened_tolerated == 0
    assert "unscreened_tolerated" not in undeclared.model_dump(mode="json")
    assert undeclared.provisional

    _tolerant(monkeypatch, UnscreenedTolerance())
    flow = prisma_flow(project)
    assert flow.unscreened_tolerated == 1 and flow.unscreened_tolerated_works == [last]
    assert flow.unscreened_tolerated <= flow.pending
    assert flow.excluded_total + flow.pending + flow.included == flow.screened
    assert last not in flow.excluded
    assert flow.provisional == (flow.pending - 1 > 0)
    dump = flow.model_dump(mode="json")
    assert dump["unscreened_tolerated"] == 1 and dump["unscreened_tolerated_works"] == [last]
    markdown = prisma_markdown(flow)
    assert "left unscreened within the declared tolerance" in markdown and last in markdown
    assert "unscreened (declared tolerance)" in prisma_svg(flow)

    report = methods_report(project)
    statement = render_methods(
        report.model_copy(update={"unscreened_tolerance": "fewer than 3 records"})
    )
    assert "declared tolerance" in statement and "1 were, listed in the report" in statement
    assert "declared tolerance" not in render_methods(report)


# --- Declared pending tolerance for pass B works without a decision (decision 138) ---


def _pending_tolerant(monkeypatch: pytest.MonkeyPatch, fewer_than: int) -> None:
    import factory.services.tolerance as tolerance

    monkeypatch.setattr(
        tolerance,
        "pending_tolerance",
        lambda _p: UnscreenedTolerance(fewer_than=fewer_than, fraction=0.0),
    )


def _leave_b_pending(project: Project, agent: Actor, protocol_id: str) -> str:
    """Decide every ordinary work in pass A and all but one in pass B; return the one."""
    for work in _ordinary(project):
        _decide(project, agent, work, "A", "screening", "include", None, protocol_id)
    *others, last = sorted(_b_queue(project))
    for work in others:
        _decide(project, agent, work, "B", "screening", "include", None, protocol_id)
    return last


def test_pass_b_missing_within_pending_tolerance_goes_ahead_and_is_returned(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    last = _leave_b_pending(project, agent, protocol_id)
    _pending_tolerant(monkeypatch, 2)
    before = len(_events(project))

    agreement = screen_agreement(project, agent)

    assert agreement.tolerated_pending == [last]
    assert last not in {d.work_id for d in agreement.disagreements}
    assert passes_settled(project)
    assert len(_events(project)) == before


def test_pass_b_missing_beyond_or_without_tolerance_still_blocks(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    protocol_id = _ready(project, agent, human, mock_sources)
    _leave_b_pending(project, agent, protocol_id)
    with pytest.raises(FactoryValidationError) as exc:
        screen_agreement(project, agent)
    assert "still lack" in _reasons(exc)
    _pending_tolerant(monkeypatch, 1)  # one missing work is not fewer than one
    with pytest.raises(FactoryValidationError):
        screen_agreement(project, agent)
    assert not passes_settled(project)


def test_refuse_shared_uses_read_typed_not_read_all(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import factory.services.agreement as agreement_mod

    protocol_id = _ready(project, agent, human, mock_sources)
    for work in _ordinary(project):
        _decide(project, agent, work, "A", "screening", "include", None, protocol_id)
    for work in _b_queue(project):
        _decide(project, agent, work, "B", "screening", "include", None, protocol_id)

    def fail_read_all(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("read_all must not be called by _refuse_shared")

    if hasattr(agreement_mod, "read_all"):
        monkeypatch.setattr(agreement_mod, "read_all", fail_read_all)
    result = screen_agreement(project, agent)
    assert result.n_dual > 0
