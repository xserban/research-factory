"""Grounding lookup for a paper review (slice R, step 5): uncited corpus works per term, the corpus
horizon and the fixed wording; no finding is created."""

# ruff: noqa: F811
from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import text

from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.model.paper_reviews import (
    ABSENCE_NOTICE,
    NOT_IN_CORPUS,
    GroundedTerm,
    PaperReviewGrounded,
)
from factory.services import paper_ground
from factory.services.context import Project
from factory.services.paper_ground import GroundedResult, paperreview_ground
from factory.services.paper_report import paper_report, paper_report_text
from tests.extraction_helpers import screened  # noqa: F401
from tests.paper_review_helpers import BODY, forge, opened, reviewer, rows
from tests.test_corpus_search import _convert

RUN_ID = "prv_01JZ9Q3K5M7N8P0R2S4T6V8W9A"
# a session that joined no pass: the `screened` world's screeners hold S2 (R-20)
GROUND_SESSION = "01JZ9Q3K5M7N8P0R2S4T6V8W2G"


def _grounder() -> Actor:
    return reviewer(GROUND_SESSION)


def _ground(project: Project, tmp_path: Path, terms: list[str]) -> tuple[str, GroundedResult]:
    _, run = opened(project, tmp_path)
    return run, paperreview_ground(project, run, terms, actor=_grounder())


def test_model_wording_follows_the_results() -> None:
    GroundedTerm(term="attention", work_ids=["w1"])
    GroundedTerm(term="attention", statement=NOT_IN_CORPUS)
    with pytest.raises(ValueError):
        GroundedTerm(term="attention", work_ids=["w1"], statement=NOT_IN_CORPUS)
    with pytest.raises(ValueError):
        GroundedTerm(term="attention")
    with pytest.raises(ValueError):
        PaperReviewGrounded(
            run_id=RUN_ID,
            terms=[
                GroundedTerm(term="Attention", statement=NOT_IN_CORPUS),
                GroundedTerm(term="attention", statement=NOT_IN_CORPUS),
            ],
        )


def test_lookup_lists_corpus_works_and_records_one_event(
    project: Project, screened: list[str], tmp_path: Path
) -> None:
    _convert(project)
    _, done = _ground(project, tmp_path, ["transformer attention", "zebra quantum"])
    hit, miss = done.terms
    assert hit.works and hit.statement is None
    assert all(w.title or w.title == "" for w in hit.works)
    assert miss.works == () and miss.statement == NOT_IN_CORPUS
    stored = rows(project, "paper_groundings")
    assert [r[2] for r in stored] == ["transformer attention", "zebra quantum"]
    assert json.loads(str(stored[1][4])) == []
    assert rows(project, "paper_findings") == []


def test_cited_works_are_left_out(
    project: Project, screened: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _convert(project)
    run, first = _ground(project, tmp_path, ["transformer attention"])
    cited = {first.terms[0].works[0].work_id}
    monkeypatch.setattr(paper_ground, "cited_work_ids", lambda _p, _m: cited)
    second = paperreview_ground(project, run, ["transformer attention"], actor=_grounder())
    assert cited.isdisjoint(w.work_id for w in second.terms[0].works)


def test_results_per_term_are_capped(project: Project, screened: list[str], tmp_path: Path) -> None:
    _convert(project)
    _, done = _ground(project, tmp_path, ["transformer attention"])
    assert len(done.terms[0].works) <= 10


@pytest.mark.parametrize(
    "terms",
    [[], [" "], ["x" * 81], ["..."], ["a b", "A B"], [str(i) for i in range(11)]],
)
def test_bad_terms_are_refused_and_write_nothing(
    project: Project, tmp_path: Path, terms: list[str]
) -> None:
    _, run = opened(project, tmp_path)
    before = rows(project, "paper_groundings")
    with pytest.raises(FactoryValidationError) as err:
        paperreview_ground(project, run, terms, actor=_grounder())
    assert err.value.issues[0].field == "terms"
    assert rows(project, "paper_groundings") == before


def test_a_term_copying_the_manuscript_is_refused(project: Project, tmp_path: Path) -> None:
    _, run = opened(project, tmp_path)
    copied = BODY[3:40]
    with pytest.raises(FactoryValidationError) as err:
        paperreview_ground(project, run, [copied], actor=_grounder())
    assert BODY[3:23] not in str(err.value.issues)
    assert rows(project, "paper_groundings") == []


def test_actor_and_run_are_checked(project: Project, tmp_path: Path) -> None:
    _, run = opened(project, tmp_path)
    with pytest.raises(FactoryValidationError):
        paperreview_ground(project, run, ["attention"], actor=project.human_actor())
    with pytest.raises(FactoryValidationError):
        paperreview_ground(
            project,
            run,
            ["attention"],
            actor=reviewer(GROUND_SESSION, skill="rf-screening@1a2b3c4d"),
        )
    with pytest.raises(FactoryValidationError):
        paperreview_ground(project, RUN_ID, ["attention"], actor=_grounder())
    assert rows(project, "paper_groundings") == []


def test_a_forged_lookup_by_a_human_or_for_an_unknown_run_folds_nothing(
    project: Project, tmp_path: Path
) -> None:
    _, run = opened(project, tmp_path)
    payload = PaperReviewGrounded(
        run_id=run, terms=[GroundedTerm(term="attention", statement=NOT_IN_CORPUS)]
    )
    forge(project, "paper_review.grounded", payload, project.human_actor())
    other = PaperReviewGrounded(
        run_id=RUN_ID, terms=[GroundedTerm(term="attention", statement=NOT_IN_CORPUS)]
    )
    forge(project, "paper_review.grounded", other, reviewer())
    assert rows(project, "paper_groundings") == []


def test_report_block_lists_terms_wording_and_notice(
    project: Project, screened: list[str], tmp_path: Path
) -> None:
    _convert(project)
    run, _ = _ground(project, tmp_path, ["transformer attention", "zebra quantum"])
    report = paper_report(project, run)
    block = report.grounding
    assert [t.term for t in block.terms] == ["transformer attention", "zebra quantum"]
    assert block.terms[1].statement == NOT_IN_CORPUS and block.terms[1].works == []
    assert block.notice is not None and block.notice.startswith(ABSENCE_NOTICE)
    assert report.findings == [] and report.derived_findings == []
    first_text = paper_report_text(project, run)
    assert paper_report_text(project, run) == first_text  # byte-identical for one log


def test_a_term_looked_up_again_shows_its_latest_lookup(
    project: Project, screened: list[str], tmp_path: Path
) -> None:
    _convert(project)
    run, _ = _ground(project, tmp_path, ["zebra quantum"])
    paperreview_ground(project, run, ["zebra quantum"], actor=_grounder())
    assert [t.term for t in paper_report(project, run).grounding.terms] == ["zebra quantum"]
    with project.index.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM paper_groundings")).scalar_one() == 2


def test_report_without_a_lookup_has_no_notice(project: Project, tmp_path: Path) -> None:
    _, run = opened(project, tmp_path)
    block = paper_report(project, run).grounding
    assert block.terms == [] and block.notice is None
