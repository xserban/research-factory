"""The lexical ranker (shakedown la-brief-6): TF-IDF similarity to the seeds, no extra needed, and
the conductor ranks the title/abstract queue before its first screening run."""

from __future__ import annotations

import pytest

from factory.events.envelope import Actor
from factory.services import conductor
from factory.services.context import Project
from factory.services.lexical_rank import MODEL_ID, LexicalScorer, terms
from factory.services.ranking import compute_ranking, ranking_positions, to_rank
from tests.helpers import SourcesFor, _setup


def test_terms_drop_stop_words_and_add_bigrams() -> None:
    assert terms("The Gated Delta-Rule for linear attention") == [
        "gated",
        "delta-rule",
        "linear",
        "attention",
        "gated delta-rule",
        "delta-rule linear",
        "linear attention",
    ]


def test_a_candidate_sharing_rare_terms_ranks_above_an_unrelated_one() -> None:
    refs = ["Gated delta networks: linear attention with a delta rule for vision"]
    near = "A delta rule linear attention backbone for vision"
    far = "Pose estimation of cows in barns from video"
    generic = "A study of vision"
    scores = LexicalScorer().scores(refs, [far, near, generic])
    assert scores[1] > scores[2] > scores[0] == 0.0


def test_scores_are_deterministic() -> None:
    refs, cands = ["state space model for images"], ["mamba state space vision", "cows"]
    assert LexicalScorer().scores(refs, cands) == LexicalScorer().scores(refs, cands)


def test_compute_ranking_records_the_lexical_method(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    _setup(project, agent, human, mock_sources, dual_sample=0.5, random_works=3)
    event = compute_ranking(project, LexicalScorer())
    assert event.model_id == MODEL_ID
    assert event.count == len(to_rank(project))
    assert set(ranking_positions(project)) == set(to_rank(project))


def test_the_conductor_ranks_once_before_screening(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FACTORY_RANKER_MODEL", raising=False)
    _setup(project, agent, human, mock_sources, dual_sample=0.5, random_works=3)
    assert not ranking_positions(project)
    conductor.rank_before_screening(project)
    first = dict(ranking_positions(project))
    assert first
    conductor.rank_before_screening(project)  # a ranking exists: nothing is recomputed
    events = [p for p in project.paths.events_dir.rglob("*.jsonl")]
    computed = sum(f.read_text().count('"ranking.computed"') for f in events)
    assert computed == 1
    assert ranking_positions(project) == first


def test_a_refused_ranking_leaves_the_queue_unranked(project: Project) -> None:
    conductor.rank_before_screening(project)  # no seeds, nothing to rank: refused, not raised
    assert not ranking_positions(project)


def test_a_brief_ranks_lexically_even_with_embedding_weights_configured(
    project: Project,
    agent: Actor,
    human: Actor,
    mock_sources: SourcesFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Shakedown la-brief-8: SPECTER2 took 10 of a brief's 60 minutes for the same top-40 recall."""
    from types import SimpleNamespace

    from factory.model.levels import Tier
    from factory.services import project as project_module
    from factory.services.ranking import latest_ranking

    _setup(project, agent, human, mock_sources, dual_sample=0.5, random_works=3)
    monkeypatch.setenv("FACTORY_RANKER_MODEL", "/nonexistent/weights")
    monkeypatch.setattr(
        project_module, "project_levels", lambda _p: SimpleNamespace(tier=Tier.BRIEF)
    )
    conductor.rank_before_screening(project)
    view = latest_ranking(project)
    assert view is not None and view.model_id == MODEL_ID
