"""Paper review runs: open and segment (slice R, plan R-A).

Declares: `open_run`, `record_segmentation`, `get_run`, `list_segments`. The only module that
writes `paper_review.opened` and `paper_review.segmented`.

Invariants:
- A run is opened by a human, for a manuscript of this project.
- A segmentation is written by an agent of the skill `rf-paper-review` that joined no pass; its
  segments lie inside the manuscript text, may overlap, and the platform computes the coverage and
  the gaps (never the agent). Gaps are listed, not repaired.
- The segmentation and its reviewer tasks are one append: the tasks are one per segment and pass,
  passes from the tier (`PASSES_BY_TIER`). A refusal writes nothing.
- A refusal carries fixed reasons and field names, never the manuscript's text.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import JsonValue, ValidationError
from sqlalchemy import text

from factory.errors import FactoryValidationError, ValidationIssue
from factory.events.envelope import Actor
from factory.model.paper_reviews import (
    MAX_SEGMENTS,
    PASSES_BY_TIER,
    REVIEW_SKILL,
    GapEntry,
    PaperReviewOpened,
    PaperReviewSegmented,
    ReviewMode,
    RunRow,
    SegmentEntry,
    SegmentRow,
    Tier,
)
from factory.model.task import PAPER_REVIEW_SEGMENT_TASK_KIND
from factory.services.call_memo import entering
from factory.services.context import Project
from factory.services.manuscripts import (
    manuscript_text,
    refuse_pass_session,
    require_manuscript,
)
from factory.services.tasks import TaskSpec, build_task_events


def _refuse(field: str, reason: str) -> FactoryValidationError:
    return FactoryValidationError([ValidationIssue(field, reason)])


@dataclass(frozen=True)
class SegmentProposal:
    """One segment as the segmenter proposes it: a character range `[start, end)` of the manuscript
    text, a tier and a short label."""

    start: int
    end: int
    tier: Tier
    label: str


@dataclass(frozen=True)
class Segmentation:
    """What `record_segmentation` wrote: ids in the order proposed, the coverage the platform
    computed and the tasks it created."""

    segment_ids: list[str]
    task_ids: list[str]
    body_chars: int
    covered: int
    gaps: list[tuple[int, int]]


_RUN_SELECT = (
    "SELECT run_id, manuscript_id, mode, confidential, horizon, segmented, body_chars, covered "
    "FROM paper_runs"
)


def open_run(
    project: Project,
    manuscript_id: str,
    *,
    mode: ReviewMode,
    confidential: bool,
    horizon: str,
    actor: Actor,
) -> str:
    """Open a review run of a manuscript and return its id. `horizon` is the corpus horizon, a
    date. Refused, with nothing written: an actor that is not human (`actor`); an unknown
    manuscript (`manuscript_id`); a horizon that is not a date (`horizon`)."""
    if actor.kind != "human":
        raise _refuse("actor", "a review run is opened by a human")
    with project.index.exclusive():
        project.index.sync()
        require_manuscript(project, manuscript_id)
        run_id = project.ids.new("prv")
        try:
            payload = PaperReviewOpened(
                run_id=run_id,
                manuscript_id=manuscript_id,
                mode=mode,
                confidential=confidential,
                horizon=horizon,
            )
        except ValidationError:
            raise _refuse("horizon", "a date as YYYY-MM-DD") from None
        project.record(
            [
                project.events.make(
                    "paper_review.opened", payload, actor, refs=[run_id, manuscript_id]
                )
            ]
        )
        return run_id


def get_run(project: Project, run_id: str) -> RunRow | None:
    project.index.sync()
    with project.index.connect() as conn:
        row = (
            conn.execute(text(f"{_RUN_SELECT} WHERE run_id = :r"), {"r": run_id}).mappings().first()
        )
    return None if row is None else _run_row(dict(row))


def list_runs(project: Project) -> list[RunRow]:
    """The runs in the order they were opened."""
    project.index.sync()
    with project.index.connect() as conn:
        rows = conn.execute(text(f"{_RUN_SELECT} ORDER BY run_id")).mappings().all()
    return [_run_row(dict(r)) for r in rows]


def _run_row(row: dict[str, object]) -> RunRow:
    return RunRow.model_validate(
        {**row, "confidential": bool(row["confidential"]), "segmented": bool(row["segmented"])}
    )


def require_run(project: Project, run_id: str) -> RunRow:
    found = get_run(project, run_id)
    if found is None:
        raise _refuse("run_id", "unknown run")
    return found


def list_segments(project: Project, run_id: str) -> list[SegmentRow]:
    """The run's segments in the order proposed."""
    project.index.sync()
    with project.index.connect() as conn:
        rows = (
            conn.execute(
                text(
                    "SELECT segment_id, run_id, ordinal, char_start AS start, char_end AS end, "
                    "tier, label FROM paper_segments WHERE run_id = :r ORDER BY ordinal"
                ),
                {"r": run_id},
            )
            .mappings()
            .all()
        )
    return [SegmentRow.model_validate(dict(r)) for r in rows]


def coverage(
    body_chars: int, ranges: Sequence[tuple[int, int]]
) -> tuple[int, list[tuple[int, int]]]:
    """The characters of `[0, body_chars)` the ranges cover (their union) and the gaps, in order.
    Pure; ranges may overlap and come in any order."""
    covered = 0
    gaps: list[tuple[int, int]] = []
    cursor = 0
    for start, end in sorted(ranges):
        if start > cursor:
            gaps.append((cursor, start))
        if end > cursor:
            covered += end - max(start, cursor)
            cursor = end
    if cursor < body_chars:
        gaps.append((cursor, body_chars))
    return covered, gaps


def _require_segmenter(project: Project, actor: Actor) -> None:
    if actor.kind != "agent":
        raise _refuse("actor", "a segmenter session is an agent's")
    if not str(actor.skill).startswith(REVIEW_SKILL):
        raise _refuse("skill", f"a segmentation is written under the skill {REVIEW_SKILL}")
    refuse_pass_session(project, actor.session)


def record_segmentation(
    project: Project,
    run_id: str,
    proposals: Sequence[SegmentProposal],
    *,
    actor: Actor,
) -> Segmentation:
    """Record the segments of a run, compute coverage and gaps over the manuscript text, and create
    the reviewer tasks, one per segment and pass, in one append. Refused, with nothing written: an
    actor that is not an agent of the skill `rf-paper-review` or joined a pass (`actor`, `skill`,
    `session`); an unknown run (`run_id`); a run already segmented (`run_id`); no segment, or more
    than `MAX_SEGMENTS` (`segments`); a segment that is empty, negative or beyond the text, or has
    a blank or long label (`segments`); a manuscript not in this library (`manuscript_id`)."""
    with project.index.exclusive(), entering():
        project.index.sync()
        _require_segmenter(project, actor)
        run = require_run(project, run_id)
        if run.segmented:
            raise _refuse("run_id", "the run is segmented")
        if not proposals or len(proposals) > MAX_SEGMENTS:
            raise _refuse("segments", f"from 1 to {MAX_SEGMENTS} segments")
        body_chars = len(manuscript_text(project, require_manuscript(project, run.manuscript_id)))
        if body_chars < 1:
            raise _refuse("manuscript_id", "the manuscript holds no text")
        if any(not 0 <= p.start < p.end <= body_chars for p in proposals):
            raise _refuse("segments", "a segment is a non-empty range inside the text")
        segment_ids = [project.ids.new("prs") for _ in proposals]
        covered, gaps = coverage(body_chars, [(p.start, p.end) for p in proposals])
        try:
            payload = PaperReviewSegmented(
                run_id=run_id,
                body_chars=body_chars,
                segments=[
                    SegmentEntry(
                        segment_id=sid, start=p.start, end=p.end, tier=p.tier, label=p.label
                    )
                    for sid, p in zip(segment_ids, proposals, strict=True)
                ],
                covered=covered,
                gaps=[GapEntry(start=a, end=b) for a, b in gaps],
            )
        except ValidationError:
            raise _refuse("segments", "the segments do not validate") from None
        specs = [
            TaskSpec(
                PAPER_REVIEW_SEGMENT_TASK_KIND,
                _task_content(run, sid, p, n),
                refs=(run_id, sid),
            )
            for sid, p in zip(segment_ids, proposals, strict=True)
            for n in range(1, PASSES_BY_TIER[p.tier] + 1)
        ]
        task_events, made = build_task_events(project, project.system_actor(), specs)
        if made.rejected:
            raise _refuse("segments", "the review tasks do not validate")
        blob = project.blobs.put_json(
            {"run_id": run_id, "manuscript_id": run.manuscript_id, "body_chars": body_chars}
        )
        project.record(
            [
                project.events.make(
                    "paper_review.segmented",
                    payload,
                    actor,
                    refs=[run_id, run.manuscript_id, *segment_ids],
                    input_blob=blob,
                ),
                *task_events,
            ]
        )
        return Segmentation(
            segment_ids=segment_ids,
            task_ids=list(made.written),
            body_chars=body_chars,
            covered=covered,
            gaps=gaps,
        )


def _task_content(run: RunRow, segment_id: str, p: SegmentProposal, n: int) -> JsonValue:
    """Ids and numbers only: the reviewer reads the text through a read tool, as data."""
    content: dict[str, JsonValue] = {
        "run_id": run.run_id,
        "manuscript_id": run.manuscript_id,
        "segment_id": segment_id,
        "tier": p.tier.value,
        "pass": n,
        "start": p.start,
        "end": p.end,
    }
    return content
