"""`protocol_from_template` (plan 2026-11-28-review-loops): the tier's protocol template recorded
from the criteria and queries a conducted frame session gives."""

from __future__ import annotations

import pytest

from factory.clock import FixedClock
from factory.config import Settings
from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.model.protocol import Criterion, PlannedQuery, ScreeningStage
from factory.model.search import QueryKind
from factory.services import tier_protocol
from factory.services.context import Project
from factory.services.project import init_project
from factory.services.protocol import current_protocol
from factory.services.question import record_question, state_goal
from tests.helpers import SESSION, pilot_question_spec


def _project(settings: Settings, clock: FixedClock, tier: str = "brief") -> Project:
    return init_project(
        settings, "demo", None, session=SESSION, clock=clock, tier=tier,
        autonomy_level="autonomous",
    )  # fmt: skip


def _criteria() -> list[Criterion]:
    return [
        Criterion(id="IN01", statement="linear-time attention for vision",
                  rule="the title or abstract names a sub-quadratic token mixer used on images",
                  applies_at=ScreeningStage.EITHER),
        Criterion(id="EX01", statement="language only", rule="no image or video data", priority=1,
                  applies_at=ScreeningStage.EITHER),
    ]  # fmt: skip


def _q(source: str, text: str = "linear attention vision mamba rwkv") -> PlannedQuery:
    return PlannedQuery(source=source, kind=QueryKind.KEYWORD, text=text)


def _question(project: Project, agent: Actor) -> None:
    state_goal(project, agent, "Which linear attention primitive works best for vision?")
    record_question(project, agent, pilot_question_spec())


def test_the_brief_template_is_recorded_as_a_draft(
    settings: Settings, clock: FixedClock, agent: Actor
) -> None:
    project = _project(settings, clock)
    _question(project, agent)
    result = tier_protocol.record_from_template(project, agent, _criteria(), [_q("arxiv")])
    assert result.created and result.status.value == "ready"  # no person makes it ready (R-16)
    spec = current_protocol(project)
    assert spec is not None
    assert [s.name for s in spec.spec.sources] == ["arxiv"]  # la-brief-6: no OpenAlex in a brief
    assert spec.spec.screening.stop_after_consecutive_excludes is None  # la-brief-9: screen all
    reviewer = spec.spec.screening.reviewers[0]
    assert (reviewer.actor, reviewer.kind) == ("obd", "human")  # the creator, not the agent


@pytest.mark.parametrize(
    "queries",
    [[_q("arxiv"), _q("arxiv", "second")], [_q("pubmed")], [_q("openalex")]],
)
def test_queries_the_template_does_not_allow_are_refused(
    settings: Settings, clock: FixedClock, agent: Actor, queries: list[PlannedQuery]
) -> None:
    project = _project(settings, clock)
    _question(project, agent)
    with pytest.raises(FactoryValidationError):
        tier_protocol.record_from_template(project, agent, _criteria(), queries)
    assert current_protocol(project) is None


def test_no_question_or_no_template_is_refused(
    settings: Settings, clock: FixedClock, agent: Actor
) -> None:
    project = _project(settings, clock)
    with pytest.raises(FactoryValidationError, match="question first"):
        tier_protocol.record_from_template(project, agent, _criteria(), [_q("arxiv")])


def test_a_revision_of_a_ready_brief_protocol_is_an_amendment(
    settings: Settings, clock: FixedClock, agent: Actor
) -> None:
    from factory.model.protocol import CriterionEffect, ProtocolStatus

    project = _project(settings, clock)
    _question(project, agent)
    first = tier_protocol.record_from_template(project, agent, _criteria(), [_q("arxiv")])
    assert first.status is ProtocolStatus.READY  # a brief runs without a person: R-16
    both = [_q("arxiv", "linear attention vision mamba rwkv test-time training")]
    with pytest.raises(FactoryValidationError, match="amendment"):
        tier_protocol.record_from_template(project, agent, _criteria(), both)
    amended = tier_protocol.record_from_template(
        project, agent, _criteria(), both, reason="R1.F1: widen the arXiv query"
    )
    assert amended.created and amended.status is ProtocolStatus.READY
    current = current_protocol(project)
    assert current is not None and "test-time training" in current.spec.queries[0].text
    criteria = _criteria()
    criteria[0] = criteria[0].model_copy(update={"rule": "names a sub-quadratic mixer on images"})
    with pytest.raises(FactoryValidationError, match="effects"):
        tier_protocol.record_from_template(project, agent, criteria, both, reason="R2.F1")
    tier_protocol.record_from_template(
        project, agent, criteria, both, reason="R2.F1",
        effects={"IN01": CriterionEffect.CLARIFIED},
    )  # fmt: skip


def test_where_the_protocol_gates_bind_it_stays_a_draft(
    settings: Settings, clock: FixedClock, agent: Actor, monkeypatch: pytest.MonkeyPatch
) -> None:
    from factory.model.protocol import ProtocolStatus
    from factory.services import conductor

    monkeypatch.setattr(conductor, "TIER_UNBOUND_GATES", {})  # as at pilot and systematic
    project = _project(settings, clock)
    _question(project, agent)
    result = tier_protocol.record_from_template(project, agent, _criteria(), [_q("arxiv")])
    assert result.status is ProtocolStatus.DRAFT


def test_a_query_the_source_would_refuse_is_refused_at_frame(
    settings: Settings, clock: FixedClock, agent: Actor
) -> None:
    """Shakedown la-brief-3: `from_date` on arXiv was recorded and refused only at gather."""
    project = _project(settings, clock)
    _question(project, agent)
    dated = PlannedQuery(source="arxiv", kind=QueryKind.KEYWORD, text="mamba vision",
                         filters={"from_date": "2024-01-01"})  # fmt: skip
    with pytest.raises(FactoryValidationError, match="listed_since"):
        tier_protocol.record_from_template(project, agent, _criteria(), [dated])
    assert current_protocol(project) is None
    ok = dated.model_copy(update={"filters": {"listed_since": "2024-01-01"}})
    assert tier_protocol.record_from_template(project, agent, _criteria(), [ok]).created


def test_an_openalex_filter_it_does_not_have_is_refused_at_frame(
    settings: Settings, clock: FixedClock, agent: Actor
) -> None:
    """Shakedown la-brief-4: `from_year` on OpenAlex was answered 400 at gather. (Deep: a brief
    no longer searches OpenAlex.)"""
    project = _project(settings, clock, "deep")
    _question(project, agent)
    bad = PlannedQuery(source="openalex", kind=QueryKind.KEYWORD, text="mamba vision",
                       filters={"from_year": "2024"})  # fmt: skip
    with pytest.raises(FactoryValidationError, match="from_publication_date"):
        tier_protocol.record_from_template(project, agent, _criteria(), [bad])
    ok = bad.model_copy(update={"filters": {"from_publication_date": "2024-01-01"}})
    assert tier_protocol.record_from_template(project, agent, _criteria(), [ok]).created
