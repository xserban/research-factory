"""Opening and segmenting a review run (slice R, plan R-A task 2).

A refusal writes nothing: the event log and the tables are as they were."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import text

from factory.errors import FactoryValidationError
from factory.model.paper_reviews import ReviewMode, Tier
from factory.model.task import PAPER_REVIEW_SEGMENT_TASK_KIND
from factory.services.context import Project
from factory.services.manuscripts import manuscript_text, require_manuscript
from factory.services.paper_reviews import (
    SegmentProposal,
    coverage,
    get_run,
    list_runs,
    list_segments,
    open_run,
    record_segmentation,
)
from factory.services.tasks import task_counts
from tests.paper_review_helpers import (
    BODY,
    manuscript,
    opened,
    reviewer,
    segmenter,
    state,
)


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


def tasks(project: Project) -> list[tuple[str, str]]:
    project.index.sync()
    with project.index.connect() as conn:
        return [
            (str(r[0]), str(r[1]))
            for r in conn.execute(
                text("SELECT task_id, status FROM tasks WHERE kind = :k ORDER BY task_id"),
                {"k": PAPER_REVIEW_SEGMENT_TASK_KIND},
            )
        ]


# --- coverage (pure) ---


def test_coverage_of_disjoint_overlapping_and_unordered_ranges() -> None:
    assert coverage(100, [(0, 100)]) == (100, [])
    assert coverage(100, [(10, 20), (50, 60)]) == (20, [(0, 10), (20, 50), (60, 100)])
    assert coverage(100, [(50, 100), (0, 60)]) == (100, [])  # overlap counts once
    assert coverage(100, [(0, 30), (10, 20)]) == (30, [(30, 100)])  # nested
    assert coverage(10, []) == (0, [(0, 10)])


# --- open_run ---


def test_open_run_writes_one_event_and_a_row(project: Project, tmp_path: Path) -> None:
    msc = manuscript(project, tmp_path)
    run = open_run(
        project,
        msc,
        mode=ReviewMode.REFEREE,
        confidential=True,
        horizon="2026-12-01",
        actor=project.human_actor(),
    )
    assert run.startswith("prv_")
    got = get_run(project, run)
    assert got is not None
    assert (got.manuscript_id, got.mode, got.confidential, got.horizon, got.segmented) == (
        msc,
        ReviewMode.REFEREE,
        True,
        "2026-12-01",
        False,
    )
    assert [r.run_id for r in list_runs(project)] == [run]
    assert get_run(project, "prv_01JZ9Q3K5M7N8P0R2S4T6V8W99") is None


def test_open_run_refusals_write_nothing(project: Project, tmp_path: Path) -> None:
    msc = manuscript(project, tmp_path)

    def call(**over: object) -> object:
        args: dict[str, object] = {
            "mode": ReviewMode.OWN,
            "confidential": False,
            "horizon": "2026-12-01",
            "actor": project.human_actor(),
        }
        manuscript_id = str(over.pop("manuscript_id", msc))
        return lambda: open_run(project, manuscript_id, **{**args, **over})  # type: ignore[arg-type]

    refused(project, "actor", call(actor=reviewer()))
    refused(project, "manuscript_id", call(manuscript_id="msc_01JZ9Q3K5M7N8P0R2S4T6V8W99"))
    refused(project, "horizon", call(horizon="December"))
    refused(project, "horizon", call(horizon="2026-02-30"))


# --- record_segmentation ---


def proposals(*ranges: tuple[int, int, Tier]) -> list[SegmentProposal]:
    return [SegmentProposal(a, b, tier, f"Part {i}") for i, (a, b, tier) in enumerate(ranges, 1)]


def test_segmentation_records_segments_coverage_and_tasks(project: Project, tmp_path: Path) -> None:
    msc, run = opened(project, tmp_path)
    n = len(manuscript_text(project, require_manuscript(project, msc)))
    assert n == len(BODY)
    result = record_segmentation(
        project,
        run,
        proposals((0, 100, Tier.LIGHT), (90, 200, Tier.DEEP), (210, n, Tier.STANDARD)),
        actor=segmenter(),
    )
    assert len(result.segment_ids) == 3
    assert result.body_chars == n
    assert result.covered == n - 10  # a gap of ten characters at [200, 210)
    assert result.gaps == [(200, 210)]
    assert len(result.task_ids) == 4  # light 1 + deep 2 + standard 1
    segs = list_segments(project, run)
    assert [(s.ordinal, s.start, s.end, s.tier) for s in segs] == [
        (1, 0, 100, Tier.LIGHT),
        (2, 90, 200, Tier.DEEP),
        (3, 210, n, Tier.STANDARD),
    ]
    got = get_run(project, run)
    assert got is not None and got.segmented
    assert (got.body_chars, got.covered) == (n, n - 10)
    assert len(tasks(project)) == 4


def test_task_content_holds_ids_and_offsets_only(project: Project, tmp_path: Path) -> None:
    _, run = opened(project, tmp_path)
    result = record_segmentation(project, run, proposals((0, 50, Tier.DEEP)), actor=segmenter())
    contents = []
    for task_id in result.task_ids:
        project.index.sync()
        with project.index.connect() as conn:
            blob = conn.execute(
                text("SELECT content_blob FROM tasks WHERE task_id = :t"), {"t": task_id}
            ).scalar_one()
        contents.append(project.blobs.get_json(str(blob)))
    for c in contents:
        assert isinstance(c, dict)
        assert set(c) == {"run_id", "manuscript_id", "segment_id", "tier", "pass", "start", "end"}
        assert "We study" not in str(c)
    assert [c["pass"] for c in contents if isinstance(c, dict)] == [1, 2]
    assert task_counts(project).open == 0  # review tasks are not part of the counted work


def test_segmentation_refusals_write_nothing(project: Project, tmp_path: Path) -> None:
    msc, run = opened(project, tmp_path)
    n = len(BODY)
    ok = proposals((0, n, Tier.STANDARD))

    def call(
        segments: list[SegmentProposal] = ok, actor: object = segmenter(), run_id: str = run
    ) -> object:
        return lambda: record_segmentation(project, run_id, segments, actor=actor)  # type: ignore[arg-type]

    refused(project, "actor", call(actor=project.human_actor()))
    refused(project, "skill", call(actor=reviewer(skill="rf-verify@1a2b3c4d")))
    refused(project, "run_id", call(run_id="prv_01JZ9Q3K5M7N8P0R2S4T6V8W99"))
    refused(project, "segments", call(segments=[]))
    refused(project, "segments", call(segments=proposals((0, n + 1, Tier.LIGHT))))
    refused(project, "segments", call(segments=proposals((5, 5, Tier.LIGHT))))
    refused(project, "segments", call(segments=proposals((-1, 5, Tier.LIGHT))))
    refused(project, "segments", call(segments=[SegmentProposal(0, 5, Tier.LIGHT, " ")]))
    refused(project, "segments", call(segments=[SegmentProposal(0, 5, Tier.LIGHT, "x" * 81)]))
    refused(project, "segments", call(segments=ok * 201))
    assert tasks(project) == []
    assert msc


def test_a_run_is_segmented_once(project: Project, tmp_path: Path) -> None:
    _, run = opened(project, tmp_path)
    n = len(BODY)
    record_segmentation(project, run, proposals((0, n, Tier.LIGHT)), actor=segmenter())
    before = tasks(project)
    refused(
        project,
        "run_id",
        lambda: record_segmentation(
            project, run, proposals((0, 10, Tier.LIGHT)), actor=segmenter()
        ),
    )
    assert tasks(project) == before


def test_a_segment_label_that_copies_the_manuscript_is_refused(
    project: Project, tmp_path: Path
) -> None:
    from tests.paper_review_helpers import BODY, opened, segmenter

    _, run = opened(project, tmp_path)
    with pytest.raises(FactoryValidationError) as err:
        record_segmentation(
            project, run, [SegmentProposal(0, 100, Tier.STANDARD, BODY[10:60])], actor=segmenter()
        )
    assert {i.field for i in err.value.issues} == {"label"}
    assert BODY[10:30] not in str(err.value.issues)
    assert not list_segments(project, run)
