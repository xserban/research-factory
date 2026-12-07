"""Paper review runs: open and segment (slice R, plan R-A).

Declares: `open_run`, `confirm_run`, `set_tier`, `record_segmentation`, `get_run`,
`list_segments`, `refuse_blocked`. The only module that writes `paper_review.opened`,
`paper_review.confirmed`, `paper_review.tier_set` and `paper_review.segmented`.

Invariants:
- A run is opened by a human, for a manuscript of this project.
- A segmentation is written by an agent of the skill `rf-paper-review` that joined no pass; its
  segments lie inside the manuscript text, may overlap, and the platform computes the coverage and
  the gaps (never the agent). Gaps are listed, not repaired.
- The segmentation and its reviewer tasks are one append: the tasks are one per segment and pass,
  passes from the tier (`PASSES_BY_TIER`). A refusal writes nothing.
- `open_run` scans the stored text (`paper_ingest`) and records the flags, never the text. A run
  with flags is blocked: segmenting, reading, reviewing and synthesising refuse an agent until a
  human confirms (`confirm_run`, R-144).
- A tier override (`set_tier`) is a human's, before any task of the segment is claimed; it only adds
  pass tasks, never removes one.
- A refusal carries fixed reasons and field names, never the manuscript's text.
"""

from __future__ import annotations

import json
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
    PaperReviewConfirmed,
    PaperReviewOpened,
    PaperReviewSegmented,
    PaperReviewTierSet,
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
    refuse_echo,
    refuse_pass_session,
    require_manuscript,
)
from factory.services.paper_ingest import scan_manuscript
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
    "SELECT run_id, manuscript_id, mode, confidential, horizon, segmented, body_chars, covered, "
    "flags, confirmed FROM paper_runs"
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
        row = require_manuscript(project, manuscript_id)
        flags = scan_manuscript(manuscript_text(project, row))
        run_id = project.ids.new("prv")
        try:
            payload = PaperReviewOpened(
                run_id=run_id,
                manuscript_id=manuscript_id,
                mode=mode,
                confidential=confidential,
                horizon=horizon,
                flags=flags,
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
        {
            **row,
            "confidential": bool(row["confidential"]),
            "segmented": bool(row["segmented"]),
            "flags": json.loads(str(row["flags"] or "[]")),
            "confirmed": bool(row["confirmed"]),
        }
    )


def require_run(project: Project, run_id: str) -> RunRow:
    found = get_run(project, run_id)
    if found is None:
        raise _refuse("run_id", "unknown run")
    return found


def refuse_blocked(run: RunRow) -> None:
    """Refuse an agent's access to a run whose ingest flags no human confirmed (R-144), with the
    field `run_id`. Fixed reason, no text of the manuscript."""
    if run.blocked:
        raise _refuse(
            "run_id", "flagged text awaits a human's confirmation (factory paperreview confirm)"
        )


def confirm_run(project: Project, run_id: str, *, actor: Actor) -> None:
    """A human confirms a flagged run, so agent sessions may read it. Refused, with nothing
    written: an actor that is not human (`actor`); an unknown run (`run_id`); a run with no flag
    or one already confirmed (`run_id`)."""
    if actor.kind != "human":
        raise _refuse("actor", "a flagged run is confirmed by a human")
    with project.index.exclusive():
        project.index.sync()
        run = require_run(project, run_id)
        if not run.flags:
            raise _refuse("run_id", "the run has no flag to confirm")
        if run.confirmed:
            raise _refuse("run_id", "the run is confirmed")
        project.record(
            [
                project.events.make(
                    "paper_review.confirmed",
                    PaperReviewConfirmed(run_id=run_id),
                    actor,
                    refs=[run_id, run.manuscript_id],
                )
            ]
        )


def set_tier(
    project: Project, run_id: str, segment_id: str, tier: Tier, *, actor: Actor
) -> list[str]:
    """Override the tier of a segment and return the ids of the pass tasks added (none when the
    passes stay as they are). One append. Refused, with nothing written: an actor that is not
    human (`actor`); an unknown run (`run_id`); a run not segmented (`run_id`); a segment not of
    the run (`segment_id`); a segment with a task claimed, completed or released-then-claimed
    already (`segment_id`); a tier giving fewer passes than the tasks already created
    (`tier`): tasks are never deleted."""
    if actor.kind != "human":
        raise _refuse("actor", "a tier is overridden by a human")
    with project.index.exclusive(), entering():
        project.index.sync()
        run = require_run(project, run_id)
        if not run.segmented:
            raise _refuse("run_id", "the run is not segmented")
        found = [s for s in list_segments(project, run_id) if s.segment_id == segment_id]
        if not found:
            raise _refuse("segment_id", "not a segment of this run")
        seg = found[0]
        with project.index.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT status, refs FROM tasks WHERE kind = :k AND refs LIKE :like "
                    "ORDER BY task_id"
                ),
                {"k": PAPER_REVIEW_SEGMENT_TASK_KIND, "like": f'%"{segment_id}"%'},
            ).all()
        tasks = [r for r in rows if segment_id in json.loads(str(r[1]))]
        if any(str(r[0]) != "open" for r in tasks):
            raise _refuse("segment_id", "a pass of this segment is claimed already")
        wanted = PASSES_BY_TIER[tier]
        if wanted < len(tasks):
            raise _refuse("tier", "fewer passes than the tasks already created")
        proposal = SegmentProposal(seg.start, seg.end, tier, seg.label)
        specs = [
            TaskSpec(
                PAPER_REVIEW_SEGMENT_TASK_KIND,
                _task_content(run, segment_id, proposal, n),
                refs=(run_id, segment_id),
            )
            for n in range(len(tasks) + 1, wanted + 1)
        ]
        task_events, made = build_task_events(project, project.system_actor(), specs)
        if made.rejected:
            raise _refuse("tier", "the review tasks do not validate")
        project.record(
            [
                project.events.make(
                    "paper_review.tier_set",
                    PaperReviewTierSet(run_id=run_id, segment_id=segment_id, tier=tier),
                    actor,
                    refs=[run_id, segment_id],
                ),
                *task_events,
            ]
        )
        return list(made.written)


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
    a blank or long label (`segments`); a label copying the manuscript (`label`); a
    manuscript not in this library (`manuscript_id`)."""
    with project.index.exclusive(), entering():
        project.index.sync()
        _require_segmenter(project, actor)
        run = require_run(project, run_id)
        refuse_blocked(run)
        if run.segmented:
            raise _refuse("run_id", "the run is segmented")
        if not proposals or len(proposals) > MAX_SEGMENTS:
            raise _refuse("segments", f"from 1 to {MAX_SEGMENTS} segments")
        row = require_manuscript(project, run.manuscript_id)
        body_chars = len(manuscript_text(project, row))
        if body_chars < 1:
            raise _refuse("manuscript_id", "the manuscript holds no text")
        if any(not 0 <= p.start < p.end <= body_chars for p in proposals):
            raise _refuse("segments", "a segment is a non-empty range inside the text")
        for p in proposals:
            try:
                refuse_echo(project, row, p.label)
            except FactoryValidationError:
                raise _refuse("label", "does not copy the manuscript's text") from None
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
