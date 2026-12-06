"""The paper review projection: folds, guards, replay (slice R, plan R-A task 1).

A hand-written event that fails a guard stays in the log and changes nothing, on rebuild too; each
case has a control where the same event, right, folds."""

from __future__ import annotations

from pathlib import Path

from factory.events.envelope import Actor
from factory.index.default import PROJECTION_VERSION, default_projection
from factory.index.index import OMITTED_WHEN_EMPTY
from factory.model.base import StrictModel
from factory.model.paper_reviews import (
    FindingKind,
    PaperReviewFinding,
    PaperReviewOpened,
    PaperReviewSegmented,
    PaperReviewSynthesized,
    Severity,
    SynthesisEntry,
)
from factory.services.context import Project
from tests.paper_review_helpers import (
    forge,
    manuscript,
    opened,
    pid,
    reviewer,
    rows,
    segmenter,
    state,
    synthesiser,
)

TABLES = ("paper_runs", "paper_segments", "paper_findings", "paper_synthesis")
RUN = pid("prv", 1)
SEG = pid("prs", 1)


def seg_event(run: str = RUN, **over: object) -> PaperReviewSegmented:
    body: dict[str, object] = {
        "run_id": run,
        "body_chars": 100,
        "segments": [
            {"segment_id": SEG, "start": 10, "end": 60, "tier": "standard", "label": "Methods"}
        ],
        "covered": 50,
        "gaps": [{"start": 0, "end": 10}, {"start": 60, "end": 100}],
    }
    return PaperReviewSegmented.model_validate({**body, **over})


def finding_event(n: int = 1, run: str = RUN, **over: object) -> PaperReviewFinding:
    body: dict[str, object] = {
        "finding_id": pid("prf", n),
        "run_id": run,
        "segment_id": SEG,
        "kind": "statistics",
        "severity": "major",
        "quote_span": [12, 30],
        "rationale": "No variance estimate is given.",
    }
    return PaperReviewFinding.model_validate({**body, **over})


def synth_event(*entries: SynthesisEntry, run: str = RUN) -> PaperReviewSynthesized:
    return PaperReviewSynthesized(run_id=run, actions=list(entries))


def keep(n: int) -> SynthesisEntry:
    return SynthesisEntry(finding_id=pid("prf", n), action="keep", rationale="Stands.")


def inert(project: Project, type_: str, model: StrictModel, actor: Actor) -> None:
    before = state(project)
    forge(project, type_, model, actor)
    assert state(project) == before, f"{type_} by {actor.kind} folded"
    synced = project.index.state_hash()
    assert project.index.rebuild() == synced
    assert state(project) == before


def folds(project: Project, type_: str, model: StrictModel, actor: Actor) -> None:
    before = state(project)
    forge(project, type_, model, actor)
    assert state(project) != before, f"{type_} by {actor.kind} did not fold"
    synced = project.index.state_hash()
    assert project.index.rebuild() == synced


def forged_run(project: Project, tmp_path: Path) -> str:
    """A run opened by hand with a known id, on a real manuscript."""
    msc = manuscript(project, tmp_path)
    forge(
        project,
        "paper_review.opened",
        PaperReviewOpened(
            run_id=RUN,
            manuscript_id=msc,
            mode="own",
            confidential=True,
            horizon="2026-12-01",
        ),
        project.human_actor(),
    )
    return msc


def test_tables_are_omitted_when_empty_and_version_is_bumped() -> None:
    assert set(TABLES) <= OMITTED_WHEN_EMPTY
    assert set(TABLES) <= set(default_projection().metadata.tables)
    assert PROJECTION_VERSION == "100"


def test_a_log_without_reviews_keeps_its_state_hash(project: Project) -> None:
    project.index.sync()
    assert project.index.state_hash() == project.index.rebuild()


def test_a_run_folds_and_replays(project: Project, tmp_path: Path) -> None:
    msc = forged_run(project, tmp_path)
    (row,) = rows(project, "paper_runs")
    assert row[:6] == (RUN, msc, "own", 1, "2026-12-01", 0)
    assert project.index.rebuild() == project.index.state_hash()
    assert rows(project, "paper_runs") == [row]


def test_a_run_guards(project: Project, tmp_path: Path) -> None:
    msc = manuscript(project, tmp_path)
    ok = PaperReviewOpened(
        run_id=RUN,
        manuscript_id=msc,
        mode="own",
        confidential=False,
        horizon="2026-12-01",
    )
    inert(project, "paper_review.opened", ok, reviewer())  # an agent
    unknown = ok.model_copy(update={"manuscript_id": "msc_01JZ9Q3K5M7N8P0R2S4T6V8W99"})
    inert(project, "paper_review.opened", unknown, project.human_actor())
    folds(project, "paper_review.opened", ok, project.human_actor())
    inert(project, "paper_review.opened", ok, project.human_actor())  # a repeated id


def test_a_segmentation_folds(project: Project, tmp_path: Path) -> None:
    forged_run(project, tmp_path)
    folds(project, "paper_review.segmented", seg_event(), segmenter())
    (run,) = rows(project, "paper_runs")
    assert run[5:8] == (1, 100, 50)
    assert run[8] == "[[0, 10], [60, 100]]"
    ((sid, rid, ordinal, start, end, tier, label, _, _),) = rows(project, "paper_segments")
    assert (sid, rid, ordinal, start, end, tier, label) == (
        SEG,
        RUN,
        1,
        10,
        60,
        "standard",
        "Methods",
    )


def test_a_segmentation_guards(project: Project, tmp_path: Path) -> None:
    forged_run(project, tmp_path)
    inert(project, "paper_review.segmented", seg_event(), project.human_actor())
    inert(project, "paper_review.segmented", seg_event(), reviewer(skill="rf-screen@1a2b3c4d"))
    inert(project, "paper_review.segmented", seg_event(run=pid("prv", 2)), segmenter())
    folds(project, "paper_review.segmented", seg_event(), segmenter())
    inert(project, "paper_review.segmented", seg_event(), segmenter())  # already segmented


def test_a_finding_folds_and_records_its_session(project: Project, tmp_path: Path) -> None:
    forged_run(project, tmp_path)
    folds(project, "paper_review.segmented", seg_event(), segmenter())
    folds(project, "paper_review.finding", finding_event(), reviewer())
    ((fid, run, seg, kind, severity, a, b, _why, fix, session, model, _),) = rows(
        project, "paper_findings"
    )
    assert (fid, run, seg, kind, severity, (a, b), fix) == (
        pid("prf", 1),
        RUN,
        SEG,
        "statistics",
        "major",
        (12, 30),
        None,
    )
    assert session == reviewer().session
    assert model == "claude-opus-5-5"


def test_a_finding_guards(project: Project, tmp_path: Path) -> None:
    forged_run(project, tmp_path)
    inert(project, "paper_review.finding", finding_event(), reviewer())  # not segmented yet
    folds(project, "paper_review.segmented", seg_event(), segmenter())
    inert(project, "paper_review.finding", finding_event(), project.human_actor())
    inert(project, "paper_review.finding", finding_event(), reviewer(skill="rf-verify@1a2b3c4d"))
    inert(project, "paper_review.finding", finding_event(segment_id=pid("prs", 2)), reviewer())
    inert(project, "paper_review.finding", finding_event(quote_span=[5, 20]), reviewer())  # before
    inert(project, "paper_review.finding", finding_event(quote_span=[50, 61]), reviewer())  # after
    inert(project, "paper_review.finding", finding_event(run=pid("prv", 2)), reviewer())
    folds(project, "paper_review.finding", finding_event(quote_span=[10, 60]), reviewer())
    inert(project, "paper_review.finding", finding_event(), reviewer())  # a repeated id


def test_a_synthesis_folds(project: Project, tmp_path: Path) -> None:
    forged_run(project, tmp_path)
    folds(project, "paper_review.segmented", seg_event(), segmenter())
    folds(project, "paper_review.finding", finding_event(1), reviewer())
    folds(project, "paper_review.finding", finding_event(2), reviewer())
    merge = SynthesisEntry(
        finding_id=pid("prf", 2),
        action="merge",
        into=pid("prf", 1),
        rationale="Same issue.",
    )
    folds(project, "paper_review.synthesized", synth_event(keep(1), merge), synthesiser())
    got = rows(project, "paper_synthesis")
    assert [(r[1], r[2], r[3]) for r in got] == [
        (pid("prf", 1), "keep", None),
        (pid("prf", 2), "merge", pid("prf", 1)),
    ]
    # the findings stay in the log and in the table
    assert len(rows(project, "paper_findings")) == 2


def test_a_synthesis_guards(project: Project, tmp_path: Path) -> None:
    forged_run(project, tmp_path)
    inert(project, "paper_review.synthesized", synth_event(keep(1)), synthesiser())  # unsegmented
    folds(project, "paper_review.segmented", seg_event(), segmenter())
    folds(project, "paper_review.finding", finding_event(1), reviewer())
    inert(project, "paper_review.synthesized", synth_event(keep(1)), project.human_actor())
    inert(project, "paper_review.synthesized", synth_event(keep(1)), reviewer())  # its own session
    inert(project, "paper_review.synthesized", synth_event(keep(7)), synthesiser())  # unknown id
    inert(
        project, "paper_review.synthesized", synth_event(keep(1), run=pid("prv", 2)), synthesiser()
    )
    folds(project, "paper_review.synthesized", synth_event(keep(1)), synthesiser())
    inert(project, "paper_review.synthesized", synth_event(keep(1)), synthesiser())  # only one


def test_a_finding_after_the_synthesis_is_inert(project: Project, tmp_path: Path) -> None:
    forged_run(project, tmp_path)
    folds(project, "paper_review.segmented", seg_event(), segmenter())
    folds(project, "paper_review.finding", finding_event(1), reviewer())
    folds(project, "paper_review.synthesized", synth_event(keep(1)), synthesiser())
    inert(project, "paper_review.finding", finding_event(2), reviewer())


def test_a_synthesis_of_a_pass_holder_or_of_open_passes_is_inert(
    project: Project, tmp_path: Path
) -> None:
    from factory.model.paper_reviews import SynthesisAction, Tier
    from factory.services.paper_findings import (
        FindingProposal,
        paperreview_next,
        paperreview_record,
    )
    from factory.services.paper_reviews import SegmentProposal, record_segmentation
    from factory.services.tasks import release_task

    _, run = opened(project, tmp_path)
    record_segmentation(
        project, run, [SegmentProposal(0, 100, Tier.DEEP, "Intro")], actor=segmenter()
    )
    first = reviewer("01JZ9Q3K5M7N8P0R2S4T6V8W1A")
    task = paperreview_next(project, run, actor=first)
    assert task is not None
    (fid,) = paperreview_record(
        project,
        task.task_id,
        [FindingProposal(FindingKind.CLARITY, Severity.MINOR, 5, 20, "Vague.")],
        actor=first,
    )
    entry = SynthesisEntry(finding_id=fid, action=SynthesisAction.KEEP, rationale="Stands.")
    keep_it = PaperReviewSynthesized(run_id=run, actions=[entry])
    inert(project, "paper_review.synthesized", keep_it, synthesiser())  # a second pass is open
    holder = reviewer("01JZ9Q3K5M7N8P0R2S4T6V8W1B")
    held = paperreview_next(project, run, actor=holder)
    assert held is not None
    release_task(project, holder, held.task_id, "not mine")
    other = reviewer("01JZ9Q3K5M7N8P0R2S4T6V8W1C")
    done = paperreview_next(project, run, actor=other)
    assert done is not None
    paperreview_record(project, done.task_id, [], actor=other)
    inert(project, "paper_review.synthesized", keep_it, holder)  # held a pass, released it
    inert(project, "paper_review.synthesized", keep_it, other)  # held a pass, no finding
    folds(project, "paper_review.synthesized", keep_it, synthesiser())


def test_the_whole_state_replays(project: Project, tmp_path: Path) -> None:
    forged_run(project, tmp_path)
    forge(project, "paper_review.segmented", seg_event(), segmenter())
    forge(project, "paper_review.finding", finding_event(1), reviewer())
    forge(project, "paper_review.synthesized", synth_event(keep(1)), synthesiser())
    before = state(project)
    assert all(before[t] for t in TABLES)
    assert project.index.rebuild() == project.index.state_hash()
    assert state(project) == before


def test_opened_helper_makes_a_run(project: Project, tmp_path: Path) -> None:
    _, run = opened(project, tmp_path)
    assert [r[0] for r in rows(project, "paper_runs")] == [run]
