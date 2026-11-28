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
    result = tier_protocol.record_from_template(
        project, agent, _criteria(), [_q("openalex"), _q("arxiv")]
    )
    assert result.created and result.status.value == "draft"
    spec = current_protocol(project)
    assert spec is not None
    assert [s.name for s in spec.spec.sources] == ["openalex", "arxiv"]
    assert spec.spec.screening.stop_after_consecutive_excludes == 10
    reviewer = spec.spec.screening.reviewers[0]
    assert (reviewer.actor, reviewer.kind) == ("obd", "human")  # the creator, not the agent


@pytest.mark.parametrize(
    "queries",
    [[_q("openalex"), _q("openalex", "second")], [_q("pubmed")]],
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
        tier_protocol.record_from_template(project, agent, _criteria(), [_q("openalex")])
