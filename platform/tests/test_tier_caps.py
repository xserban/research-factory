"""The platform enforces the tier caps (lane L14): the title/abstract queue and the full-text
fetch stop at the caps of a `brief` or `deep` plan; legacy, pilot and systematic projects are never
capped. The caps are read from `tiers/plans.py`; the world tests lower them to a small number."""

import pytest

from factory.clock import FixedClock
from factory.config import Settings
from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.model.fulltext import Route
from factory.model.levels import Tier
from factory.model.screening import PassLabel
from factory.services import fulltext as fulltext_module
from factory.services import screening as screening_module
from factory.services.agreement import Outcome, final_outcomes
from factory.services.context import Project
from factory.services.fulltext import fetch_fulltext
from factory.services.level_statement import level_statement
from factory.services.project import init_project
from factory.services.screening import screen_next
from factory.services.tier_caps import ACQUIRE_CAP, SCREEN_CAP, tier_cap
from factory.tiers.plans import PLANS
from tests.fulltext_helpers import _promoted_corpus
from tests.helpers import SESSION, SourcesFor
from tests.route_helpers import always, retrieved, routes_for
from tests.screening_helpers import _batch

SMALL = 1


def _promoted(project: Project) -> list[str]:
    return sorted(
        w for w, outcome in final_outcomes(project).items() if outcome is Outcome.INCLUDED
    )


def _tier_project(settings: Settings, clock: FixedClock, tier: str | None, slug: str) -> Project:
    return init_project(
        settings, slug, None if tier else "pilot", session=SESSION, clock=clock, tier=tier
    )


def test_caps_come_from_the_plan_for_brief_and_deep_only(
    settings: Settings, clock: FixedClock
) -> None:
    for tier in ("brief", "deep"):
        project = _tier_project(settings, clock, tier, tier)
        plan = PLANS[Tier(tier)]
        assert tier_cap(project, SCREEN_CAP) == plan.stage("screen").caps.get("max_screened")
        assert tier_cap(project, ACQUIRE_CAP) == plan.stage("acquire").caps["max_included"]
    for tier in ("pilot", "systematic", None):
        project = _tier_project(settings, clock, tier, f"u-{tier or 'legacy'}")
        assert tier_cap(project, SCREEN_CAP) is None
        assert tier_cap(project, ACQUIRE_CAP) is None


def test_the_level_statement_lists_the_caps(settings: Settings, clock: FixedClock) -> None:
    project = _tier_project(settings, clock, "brief", "stated")
    text = "\n".join(level_statement(project).lines)
    assert "screen: units per run capped at 100" in text
    assert "acquire: max included capped at" in text


def test_screening_refuses_past_the_cap(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    batch = _batch(project, agent, human, mock_sources)
    assert len(batch.records) >= SMALL
    before = len(list(project.paths.events_dir.rglob("*.jsonl")))
    monkeypatch.setattr(screening_module, "tier_cap", lambda _p, _which: SMALL)
    with pytest.raises(FactoryValidationError) as refused:
        screen_next(project, agent, PassLabel.A)
    [issue] = refused.value.issues
    assert issue.field == "tier"
    assert issue.reason.startswith("tier-cap-reached")
    assert "1" in issue.reason and "max_screened" in issue.reason
    assert len(list(project.paths.events_dir.rglob("*.jsonl"))) == before


def test_a_screened_batch_still_counts_against_the_cap(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Shakedown la-brief-4: a batch whose task was completed fell out of the served count, so a
    brief screened 390 records against a cap of 40."""
    from factory.services.screening import screen_record
    from tests.screening_helpers import _item

    batch = _batch(project, agent, human, mock_sources)
    result = screen_record(project, agent, batch.task_id, [_item(r) for r in batch.records])
    assert result.rejected == []
    monkeypatch.setattr(screening_module, "tier_cap", lambda _p, _which: SMALL)
    with pytest.raises(FactoryValidationError, match="tier-cap-reached"):
        screen_next(project, agent, PassLabel.A)


def test_screening_without_a_cap_is_unchanged(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    _batch(project, agent, human, mock_sources)
    assert screen_next(project, agent, PassLabel.A) is not None


def test_fetch_stops_at_the_cap(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _promoted_corpus(project, agent, human, mock_sources)
    stubs = routes_for(arxiv_html=always(retrieved(Route.ARXIV_HTML, b"x")))
    promoted = _promoted(project)
    assert len(promoted) >= 2
    cap = len(promoted) - 1
    monkeypatch.setattr(fulltext_module, "tier_cap", lambda _p, _which: cap)
    first = fetch_fulltext(project, routes=stubs, limit=20)
    assert len(first.works) == cap
    with pytest.raises(FactoryValidationError) as refused:
        fetch_fulltext(project, routes=stubs, limit=20)
    [issue] = refused.value.issues
    assert issue.field == "tier"
    assert issue.reason.startswith("tier-cap-reached")
    assert "max_included" in issue.reason


def test_a_capped_fetch_takes_the_best_ranked_works_first(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """la-brief-9: with every record screened, an id-ordered cut read the alphabetically first
    includes; the default selection now follows the ranking."""
    from factory.services import ranked_queue

    _promoted_corpus(project, agent, human, mock_sources)
    stubs = routes_for(arxiv_html=always(retrieved(Route.ARXIV_HTML, b"x")))
    by_id = sorted(_promoted(project))
    assert len(by_id) >= 2
    best = by_id[-1]  # last by id, first by rank
    monkeypatch.setattr(
        ranked_queue, "ranking_positions", lambda _p: {w: i for i, w in enumerate(reversed(by_id))}
    )
    monkeypatch.setattr(fulltext_module, "tier_cap", lambda _p, _which: 1)
    assert [w.work_id for w in fetch_fulltext(project, routes=stubs, limit=20).works] == [best]


def test_fetch_without_a_cap_takes_every_promoted_work(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
) -> None:
    _promoted_corpus(project, agent, human, mock_sources)
    stubs = routes_for(arxiv_html=always(retrieved(Route.ARXIV_HTML, b"x")))
    summary = fetch_fulltext(project, routes=stubs, limit=20)
    assert len(summary.works) == len(_promoted(project))


# --- finding I4: which caps the platform enforces ---------------------------------------------


def test_every_cap_of_every_plan_is_marked_enforced_or_advisory() -> None:
    from factory.services.tier_caps import cap_enforcement

    for tier in (Tier.BRIEF, Tier.DEEP):
        for stage in PLANS[tier].stages:
            for key in stage.caps:
                assert cap_enforcement(stage.stage_id, key) in ("enforced", "advisory")
    assert cap_enforcement("screen", "max_screened") == "enforced"
    assert cap_enforcement("acquire", "max_included") == "enforced"
    assert cap_enforcement("gather", "sources") == "advisory"
    assert cap_enforcement("gather", "snowball_rounds") == "advisory"


def test_cap_lines_name_the_enforcement(settings: Settings, clock: FixedClock) -> None:
    from factory.services.tier_caps import cap_lines

    lines = cap_lines(Tier.BRIEF)
    assert "cap gather sources: 2 (advisory)" in lines
    assert "cap screen units_per_run: 100 (enforced)" in lines
    assert not any("max_screened" in line for line in lines)  # a brief screens every record
    assert cap_lines(Tier.PILOT) == ()
    project = _tier_project(settings, clock, "brief", "brief")
    assert "cap gather sources: 2 (advisory)" in level_statement(project).lines


def test_the_brief_gather_stage_has_no_snowball_tool_where_the_plan_allows_no_round(
    settings: Settings, clock: FixedClock
) -> None:
    from factory.services.runner import stage_spec

    snow = "mcp__factory__snowball_round"
    brief = _tier_project(settings, clock, "brief", "brief")
    assert snow not in stage_spec(brief, "gather").tools
    deep = _tier_project(settings, clock, "deep", "deep")
    assert snow in stage_spec(deep, "gather").tools  # the deep plan allows a round


def test_a_brief_screening_run_takes_100_records(settings: Settings, clock: FixedClock) -> None:
    """la-brief-9: a brief screens every record; at the plan's 30 papers a run that is 60 runs."""
    from factory.services.conductor import _screen_units

    assert _screen_units(_tier_project(settings, clock, "brief", "b100")) == 100
    assert _screen_units(_tier_project(settings, clock, "pilot", "p100")) is None
