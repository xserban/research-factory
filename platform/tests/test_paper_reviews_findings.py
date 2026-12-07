"""Findings and synthesis of a paper review (slice R, plans R-B, R-D); a refusal writes nothing."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import text

from factory.errors import FactoryValidationError
from factory.model.paper_reviews import (
    FindingKind,
    Severity,
    SynthesisAction,
    SynthesisEntry,
    Tier,
)
from factory.services.context import Project
from factory.services.paper_findings import (
    FindingProposal,
    paperreview_next,
    paperreview_read,
    paperreview_record,
    paperreview_synthesis_record,
)
from factory.services.paper_reviews import SegmentProposal, list_segments, record_segmentation
from factory.services.tasks import get_task, release_task
from tests.helpers import S3
from tests.paper_review_helpers import (
    BODY,
    opened,
    pid,
    reviewer,
    segmenter,
    state,
    synthesiser,
)

SESSION_A = "01JZ9Q3K5M7N8P0R2S4T6V8W1A"
SESSION_B = "01JZ9Q3K5M7N8P0R2S4T6V8W1B"


def log_size(project: Project) -> int:
    project.index.sync()
    with project.index.connect() as conn:
        return int(conn.execute(text("SELECT COUNT(*) FROM events")).scalar_one())


def refused(project: Project, field: str, call: object) -> None:
    before, size = state(project), log_size(project)
    assert callable(call)
    with pytest.raises(FactoryValidationError) as err:
        call()
    assert field in {i.field for i in err.value.issues}
    assert state(project) == before
    assert log_size(project) == size


def segmented(
    project: Project, tmp_path: Path, tier: Tier = Tier.STANDARD, body: str = BODY
) -> tuple[str, str, str]:
    """A segmented run with one segment `[0, 100)`: `(manuscript_id, run_id, segment_id)`."""
    msc, run = opened(project, tmp_path, body=body)
    record_segmentation(project, run, [SegmentProposal(0, 100, tier, "Intro")], actor=segmenter())
    return msc, run, list_segments(project, run)[0].segment_id


def finding(start: int = 5, end: int = 20, **over: object) -> FindingProposal:
    args: dict[str, object] = {
        "kind": FindingKind.UNSUPPORTED_CLAIM,
        "severity": Severity.MAJOR,
        "start": start,
        "end": end,
        "rationale": "The claim has no stated support.",
        "fix": "Cite the evidence.",
    }
    return FindingProposal(**{**args, **over})  # type: ignore[arg-type]


# --- next ---


def test_next_leases_ids_and_offsets_only(project: Project, tmp_path: Path) -> None:
    _, run, seg = segmented(project, tmp_path)
    task = paperreview_next(project, run, actor=reviewer(SESSION_A))
    assert task is not None
    assert (task.run_id, task.segment_id, task.start, task.end, task.pass_no) == (
        run,
        seg,
        0,
        100,
        1,
    )
    assert "We study" not in task.model_dump_json()
    again = paperreview_next(project, run, actor=reviewer(SESSION_A))
    assert again is not None and again.task_id == task.task_id  # served again, not a second claim
    assert paperreview_next(project, run, actor=reviewer(SESSION_B)) is None


def test_next_refusals(project: Project, tmp_path: Path) -> None:
    _, run, _ = segmented(project, tmp_path)
    refused(project, "actor", lambda: paperreview_next(project, run, actor=project.human_actor()))
    refused(
        project,
        "skill",
        lambda: paperreview_next(project, run, actor=reviewer(skill="rf-verify@1a2b3c4d")),
    )
    refused(project, "run_id", lambda: paperreview_next(project, pid("prv", 99), actor=reviewer()))


def test_the_two_passes_of_a_deep_segment_are_of_two_sessions(
    project: Project, tmp_path: Path
) -> None:
    _, run, _ = segmented(project, tmp_path, Tier.DEEP)
    first = paperreview_next(project, run, actor=reviewer(SESSION_A))
    assert first is not None
    paperreview_record(project, first.task_id, [], actor=reviewer(SESSION_A))
    assert paperreview_next(project, run, actor=reviewer(SESSION_A)) is None
    second = paperreview_next(project, run, actor=reviewer(SESSION_B))
    assert second is not None and second.pass_no == 2


# --- read ---


def test_read_serves_a_segment_or_the_whole_manuscript(project: Project, tmp_path: Path) -> None:
    _, run, seg = segmented(project, tmp_path)
    part = paperreview_read(project, run, segment_id=seg, actor=reviewer())
    assert (part.start, part.end, part.text) == (0, 100, BODY[:100])
    whole = paperreview_read(project, run, full=True, actor=reviewer())
    assert (whole.start, whole.end, whole.text) == (0, len(BODY), BODY)
    assert whole.segment_id is None


def test_read_refusals(project: Project, tmp_path: Path) -> None:
    _, run, seg = segmented(project, tmp_path)
    refused(
        project,
        "actor",
        lambda: paperreview_read(project, run, full=True, actor=project.human_actor()),
    )
    refused(project, "segment_id", lambda: paperreview_read(project, run, actor=reviewer()))
    refused(
        project,
        "segment_id",
        lambda: paperreview_read(project, run, segment_id=seg, full=True, actor=reviewer()),
    )
    refused(
        project,
        "segment_id",
        lambda: paperreview_read(project, run, segment_id=pid("prs", 99), actor=reviewer()),
    )
    other = pid("prv", 99)
    refused(
        project, "run_id", lambda: paperreview_read(project, other, full=True, actor=reviewer())
    )


# --- record ---


def test_record_writes_findings_and_completes_the_pass(project: Project, tmp_path: Path) -> None:
    _, run, seg = segmented(project, tmp_path)
    actor = reviewer(SESSION_A)
    task = paperreview_next(project, run, actor=actor)
    assert task is not None
    ids = paperreview_record(project, task.task_id, [finding(), finding(30, 60)], actor=actor)
    assert len(ids) == 2 and all(i.startswith("prf_") for i in ids)
    project.index.sync()
    with project.index.connect() as conn:
        rows = conn.execute(
            text("SELECT segment_id, span_start, span_end FROM paper_findings ORDER BY span_start")
        ).all()
    assert [tuple(r) for r in rows] == [(seg, 5, 20), (seg, 30, 60)]
    done = get_task(project, task.task_id)
    assert done is not None and done.status.value == "completed"


def test_a_pass_may_find_nothing(project: Project, tmp_path: Path) -> None:
    _, run, _ = segmented(project, tmp_path)
    actor = reviewer(SESSION_A)
    task = paperreview_next(project, run, actor=actor)
    assert task is not None
    assert paperreview_record(project, task.task_id, [], actor=actor) == []
    done = get_task(project, task.task_id)
    assert done is not None and done.status.value == "completed"


def test_record_refusals_write_nothing(project: Project, tmp_path: Path) -> None:
    _, run, _ = segmented(project, tmp_path)
    actor = reviewer(SESSION_A)
    task = paperreview_next(project, run, actor=actor)
    assert task is not None
    tid = task.task_id

    def call(*items: FindingProposal, who: object = actor, task_id: str = tid) -> object:
        return lambda: paperreview_record(project, task_id, list(items), actor=who)  # type: ignore[arg-type]

    refused(project, "quote_span", call(finding(50, 101)))  # past the segment
    refused(project, "quote_span", call(finding(0, len(BODY) + 1)))  # past the manuscript
    refused(project, "quote_span", call(finding(10, 10)))
    refused(project, "quote_span", call(finding(-1, 10)))
    refused(project, "rationale", call(finding(rationale=BODY[10:60])))  # echo
    refused(project, "fix", call(finding(fix=BODY[10:60])))  # echo
    refused(project, "finding", call(finding(rationale=" ")))
    refused(project, "findings", call(*[finding()] * 101))
    refused(project, "actor", call(who=project.human_actor()))
    refused(project, "task_id", call(who=reviewer(SESSION_B)))  # not the holder
    refused(project, "task_id", call(task_id="tsk_01JZ9Q3K5M7N8P0R2S4T6V8W99"))
    done = get_task(project, tid)
    assert done is not None and done.status.value == "claimed"


def test_a_pass_is_recorded_once(project: Project, tmp_path: Path) -> None:
    _, run, _ = segmented(project, tmp_path)
    actor = reviewer(SESSION_A)
    task = paperreview_next(project, run, actor=actor)
    assert task is not None
    paperreview_record(project, task.task_id, [finding()], actor=actor)
    refused(
        project,
        "task_id",
        lambda: paperreview_record(project, task.task_id, [finding()], actor=actor),
    )


# --- synthesis ---


def two_findings(project: Project, tmp_path: Path) -> tuple[str, list[str]]:
    _, run, _ = segmented(project, tmp_path, Tier.DEEP)
    ids: list[str] = []
    for session in (SESSION_A, SESSION_B):
        actor = reviewer(session)
        task = paperreview_next(project, run, actor=actor)
        assert task is not None
        ids += paperreview_record(project, task.task_id, [finding()], actor=actor)
    return run, ids


def test_synthesis_records_actions_and_keeps_every_finding(
    project: Project, tmp_path: Path
) -> None:
    run, (a, b) = two_findings(project, tmp_path)
    n = paperreview_synthesis_record(
        project,
        run,
        [
            SynthesisEntry(
                finding_id=a,
                action=SynthesisAction.KEEP,
                severity=Severity.CRITICAL,
                rationale="Both passes found it.",
            ),
            SynthesisEntry(
                finding_id=b, action=SynthesisAction.MERGE, into=a, rationale="Same point."
            ),
        ],
        actor=synthesiser(),
    )
    assert n == 2
    project.index.sync()
    with project.index.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM paper_findings")).scalar_one() == 2
        assert conn.execute(text("SELECT COUNT(*) FROM paper_synthesis")).scalar_one() == 2


def test_synthesis_refusals_write_nothing(project: Project, tmp_path: Path) -> None:
    run, (a, b) = two_findings(project, tmp_path)
    keep = SynthesisEntry(finding_id=a, action=SynthesisAction.KEEP, rationale="Stands.")

    def call(*items: SynthesisEntry, who: object = synthesiser(), run_id: str = run) -> object:
        return lambda: paperreview_synthesis_record(project, run_id, list(items), actor=who)  # type: ignore[arg-type]

    refused(project, "session", call(keep, who=reviewer(SESSION_A)))  # reviewed the run
    refused(project, "actor", call(keep, who=project.human_actor()))
    refused(project, "actions", call())
    refused(
        project,
        "actions",
        call(SynthesisEntry(finding_id=pid("prf", 9), action=SynthesisAction.DROP, rationale="x")),
    )
    refused(
        project,
        "actions",
        call(
            SynthesisEntry(
                finding_id=a, action=SynthesisAction.MERGE, into=pid("prf", 9), rationale="x"
            )
        ),
    )
    refused(
        project,
        "rationale",
        call(SynthesisEntry(finding_id=a, action=SynthesisAction.KEEP, rationale=BODY[10:60])),
    )
    refused(project, "run_id", call(keep, run_id=pid("prv", 99)))
    assert paperreview_synthesis_record(project, run, [keep], actor=synthesiser()) == 1
    refused(project, "run_id", call(keep))  # once
    assert S3 and b


# --- independence and timing of the synthesis (review findings 1 and 5) ---


def test_a_session_that_held_a_pass_never_synthesises_the_run(
    project: Project, tmp_path: Path
) -> None:
    run, (a, _b) = two_findings(project, tmp_path)
    keep = SynthesisEntry(finding_id=a, action=SynthesisAction.KEEP, rationale="Stands.")
    # a third session that only held and released a pass, and one that completed with no finding
    third = reviewer("01JZ9Q3K5M7N8P0R2S4T6V8W1C")
    # a second manuscript (the library refuses the same bytes twice)
    _, run2, _ = segmented(project, tmp_path, Tier.STANDARD, body=BODY + " A last remark.")
    task = paperreview_next(project, run2, actor=third)
    assert task is not None
    release_task(project, third, task.task_id, "not mine")
    other = reviewer("01JZ9Q3K5M7N8P0R2S4T6V8W1D")
    mine = paperreview_next(project, run2, actor=other)
    assert mine is not None
    assert paperreview_record(project, mine.task_id, [], actor=other) == []  # zero findings
    refused(
        project,
        "session",
        lambda: paperreview_synthesis_record(project, run2, [keep], actor=other),
    )
    assert paperreview_synthesis_record(project, run, [keep], actor=synthesiser()) == 1


def test_a_synthesising_session_takes_no_pass_and_a_synthesised_run_takes_no_finding(
    project: Project, tmp_path: Path
) -> None:
    run, (a, _b) = two_findings(project, tmp_path)
    keep = SynthesisEntry(finding_id=a, action=SynthesisAction.KEEP, rationale="Stands.")
    paperreview_synthesis_record(project, run, [keep], actor=synthesiser())
    refused(project, "session", lambda: paperreview_next(project, run, actor=synthesiser()))


def test_synthesis_waits_for_every_pass_and_a_synthesised_run_refuses_findings(
    project: Project, tmp_path: Path
) -> None:
    _, run, _ = segmented(project, tmp_path, Tier.DEEP)
    first = reviewer(SESSION_A)
    task = paperreview_next(project, run, actor=first)
    assert task is not None
    ids = paperreview_record(project, task.task_id, [finding()], actor=first)
    keep = SynthesisEntry(finding_id=ids[0], action=SynthesisAction.KEEP, rationale="Stands.")
    refused(  # the second pass is open
        project,
        "run_id",
        lambda: paperreview_synthesis_record(project, run, [keep], actor=synthesiser()),
    )
    second = reviewer(SESSION_B)
    late = paperreview_next(project, run, actor=second)
    assert late is not None
    refused(
        project,
        "run_id",
        lambda: paperreview_synthesis_record(project, run, [keep], actor=synthesiser()),
    )
    paperreview_record(project, late.task_id, [], actor=second)
    paperreview_synthesis_record(project, run, [keep], actor=synthesiser())
