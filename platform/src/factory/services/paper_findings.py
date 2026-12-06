"""Findings of a paper review and their synthesis (slice R, plans R-B and R-D).

Declares: `paperreview_next`, `paperreview_read`, `paperreview_record`,
`paperreview_synthesis_record`, `FindingProposal`. The only module that writes
`paper_review.finding` and `paper_review.synthesized`.

Invariants:
- A reviewer is an agent of the skill `rf-paper-review` that joined no pass. It leases one segment
  task at a time; the task holds ids and offsets only, and the text is served by
  `paperreview_read`, as data, from the library the manuscript tools read.
- A finding's span lies inside the manuscript text and inside the leased segment; a rationale or fix
  that copies `MIN_ECHO` characters of the manuscript is refused. No event holds the manuscript.
- A pass is one task: recording its findings (none is allowed) completes it, in one append. Two
  passes of one segment are of different sessions, so they are independent.
- The synthesis is of a session that never held a pass of the run (released, expired or completed
  with no finding included) and wrote no finding of it, once every pass is completed; it names
  findings of the run only. A run synthesized takes no more passes or findings. Every finding
  stays in the log whatever the synthesis does with it.
- A refusal carries fixed reasons and field names, never the manuscript's text, and writes nothing.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import JsonValue, ValidationError
from sqlalchemy import text

from factory.clock import format_ts
from factory.errors import FactoryValidationError, ValidationIssue
from factory.events.envelope import Actor
from factory.model.manuscripts import ManuscriptRow
from factory.model.paper_reviews import (
    MAX_ACTIONS,
    REVIEW_SKILL,
    FindingKind,
    PaperReviewFinding,
    PaperReviewSynthesized,
    PaperTask,
    SegmentText,
    Severity,
    SynthesisEntry,
    Tier,
)
from factory.model.task import PAPER_REVIEW_SEGMENT_TASK_KIND, Task, TaskCompleted
from factory.services.call_memo import entering
from factory.services.context import Project
from factory.services.manuscripts import (
    format_of,
    manuscript_text,
    refuse_echo,
    refuse_pass_session,
    require_manuscript,
)
from factory.services.paper_reviews import list_segments, refuse_blocked, require_run
from factory.services.tasks import claim_next, require_holder, task_content
from factory.writing.segment import mask

MAX_FINDINGS_PER_PASS = 100


def _refuse(field: str, reason: str) -> FactoryValidationError:
    return FactoryValidationError([ValidationIssue(field, reason)])


@dataclass(frozen=True)
class FindingProposal:
    """One finding as a reviewer proposes it: a character range `[start, end)` of the manuscript
    text it is about, and bounded prose."""

    kind: FindingKind
    severity: Severity
    start: int
    end: int
    rationale: str
    fix: str | None = None


def _require_reviewer(project: Project, actor: Actor) -> None:
    if actor.kind != "agent":
        raise _refuse("actor", "a reviewer session is an agent's")
    if not str(actor.skill).startswith(REVIEW_SKILL):
        raise _refuse("skill", f"a finding is written under the skill {REVIEW_SKILL}")
    refuse_pass_session(project, actor.session)


def _parse_task(task: Task, content: JsonValue) -> PaperTask:
    if not isinstance(content, dict):
        raise _refuse("task_id", "not a paper review task")
    try:
        return PaperTask(
            task_id=task.task_id,
            run_id=str(content["run_id"]),
            manuscript_id=str(content["manuscript_id"]),
            segment_id=str(content["segment_id"]),
            tier=Tier(str(content["tier"])),
            pass_no=int(str(content["pass"])),
            start=int(str(content["start"])),
            end=int(str(content["end"])),
        )
    except (KeyError, ValueError, ValidationError):
        raise _refuse("task_id", "not a paper review task") from None


def _sessions_of_segment(project: Project, segment_id: str, *, besides: str) -> set[str]:
    """Sessions that claimed another task of the segment: a second pass is not theirs."""
    with project.index.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT task_id, claim_session, refs FROM tasks "
                "WHERE kind = :k AND claim_session IS NOT NULL AND refs LIKE :like"
            ),
            {"k": PAPER_REVIEW_SEGMENT_TASK_KIND, "like": f'%"{segment_id}"%'},
        ).all()
    found: set[str] = set()
    for task_id, session, refs in rows:
        try:
            named = json.loads(str(refs))
        except ValueError:
            continue
        if segment_id in named and str(task_id) != besides:
            found.add(str(session))
    return found


def _run_sessions(project: Project, run_id: str) -> set[str]:
    """Sessions that ever held a pass of the run or wrote a finding of it."""
    with project.index.connect() as conn:
        held = conn.execute(
            text("SELECT session FROM paper_passholders WHERE run_id = :r"), {"r": run_id}
        ).all()
        wrote = conn.execute(
            text("SELECT session FROM paper_findings WHERE run_id = :r"), {"r": run_id}
        ).all()
    return {str(r[0]) for r in held} | {str(r[0]) for r in wrote}


def _synthesized(project: Project, run_id: str) -> bool:
    with project.index.connect() as conn:
        return (
            conn.execute(
                text("SELECT 1 FROM paper_synthesis WHERE run_id = :r LIMIT 1"), {"r": run_id}
            ).first()
            is not None
        )


def _synthesis_sessions(project: Project, run_id: str) -> set[str]:
    with project.index.connect() as conn:
        rows = conn.execute(
            text("SELECT session FROM paper_synthesis WHERE run_id = :r"), {"r": run_id}
        ).all()
    return {str(r[0]) for r in rows}


def paperreview_next(project: Project, run_id: str, *, actor: Actor) -> PaperTask | None:
    """Lease the next open segment task of the run to `actor`, ids and offsets only; the task it
    already holds is served again. None when nothing is left for it: no open task, or only second
    passes of segments it reviewed. Refused: an actor that is not a reviewer (`actor`, `skill`,
    `session`); an unknown run (`run_id`); a session that synthesized the run (`session`)."""
    with project.index.exclusive(), entering():
        project.index.sync()
        _require_reviewer(project, actor)
        refuse_blocked(require_run(project, run_id))
        if actor.session in _synthesis_sessions(project, run_id):
            raise _refuse("session", "a session that synthesized the run takes no pass of it")
        # a task held already is served again
        with project.index.connect() as conn:
            held = conn.execute(
                text(
                    "SELECT task_id FROM tasks WHERE kind = :k AND status = 'claimed' "
                    "AND claim_session = :s AND lease_until > :now AND refs LIKE :like "
                    "ORDER BY task_id"
                ),
                {
                    "k": PAPER_REVIEW_SEGMENT_TASK_KIND,
                    "s": actor.session,
                    "now": format_ts(project.clock.now()),
                    "like": f'%"{run_id}"%',
                },
            ).first()
        if held is not None:
            task = require_holder(project, actor, str(held[0]))
            return _parse_task(task, task_content(project, task))

        def acceptable(content: JsonValue) -> bool:
            if not isinstance(content, dict) or content.get("run_id") != run_id:
                return False
            seg = str(content.get("segment_id"))
            return actor.session not in _sessions_of_segment(project, seg, besides="")

        claimed = claim_next(project, actor, PAPER_REVIEW_SEGMENT_TASK_KIND, accept=acceptable)
        if claimed is None:
            return None
        return _parse_task(claimed, task_content(project, claimed))


def _served(project: Project, row: ManuscriptRow) -> str:
    """The manuscript text as `manuscript_read` serves it: masked, of the same length."""
    try:
        return mask(manuscript_text(project, row), format_of(row.format), row.segmenter)
    except KeyError:
        raise _refuse("manuscript_id", "segmented by a version not held here") from None


def paperreview_read(
    project: Project,
    run_id: str,
    *,
    segment_id: str | None = None,
    full: bool = False,
    actor: Actor,
) -> SegmentText:
    """The text of one segment of the run, or of the whole manuscript when `full`, as data, with
    the offsets it starts and ends at. Writes nothing. Refused: an actor that is not a reviewer
    (`actor`, `skill`, `session`); an unknown run (`run_id`); a run not segmented (`run_id`);
    neither a segment nor `full`, or both, or a segment not of this run (`segment_id`)."""
    project.index.sync()
    _require_reviewer(project, actor)
    run = require_run(project, run_id)
    refuse_blocked(run)
    if not run.segmented:
        raise _refuse("run_id", "the run is not segmented")
    if full == (segment_id is not None):
        raise _refuse("segment_id", "name a segment, or ask for the whole manuscript")
    row = require_manuscript(project, run.manuscript_id)
    body = _served(project, row)
    start, end = 0, len(body)
    if segment_id is not None:
        found = [s for s in list_segments(project, run_id) if s.segment_id == segment_id]
        if not found:
            raise _refuse("segment_id", "not a segment of this run")
        start, end = found[0].start, found[0].end
    return SegmentText(
        run_id=run_id,
        manuscript_id=run.manuscript_id,
        segment_id=segment_id,
        start=start,
        end=end,
        text=body[start:end],
    )


def _no_echo(project: Project, row: ManuscriptRow, field: str, value: str | None) -> None:
    try:
        refuse_echo(project, row, value)
    except FactoryValidationError:
        raise _refuse(field, "does not copy the manuscript's text") from None


def paperreview_record(
    project: Project,
    task_id: str,
    findings: Sequence[FindingProposal],
    *,
    actor: Actor,
) -> list[str]:
    """Record the findings of the pass `task_id`, which `actor` holds, complete the task and return
    the finding ids in order. No finding is allowed: the pass found nothing. Refused, with nothing
    written: an actor that is not a reviewer (`actor`, `skill`, `session`); a task not held or not a
    paper review task (`task_id`); a session that reviewed another pass of this segment (`session`);
    more than `MAX_FINDINGS_PER_PASS` (`findings`); a span that is empty, outside the manuscript or
    outside the leased segment (`quote_span`); a rationale or fix that is blank, long or copies the
    manuscript (`rationale`, `fix`, `findings`); a run already synthesized
    (`run_id`). The task's content is the `input_blob`."""
    with project.index.exclusive(), entering():
        project.index.sync()
        _require_reviewer(project, actor)
        task = require_holder(project, actor, task_id)
        if task.kind != PAPER_REVIEW_SEGMENT_TASK_KIND:
            raise _refuse("task_id", "not a paper review task")
        leased = _parse_task(task, task_content(project, task))
        refuse_blocked(require_run(project, leased.run_id))
        if _synthesized(project, leased.run_id):
            raise _refuse("run_id", "the run is synthesized")
        if actor.session in _sessions_of_segment(project, leased.segment_id, besides=task_id):
            raise _refuse("session", "another pass of this segment is yours")
        if len(findings) > MAX_FINDINGS_PER_PASS:
            raise _refuse("findings", f"at most {MAX_FINDINGS_PER_PASS} findings in a pass")
        row = require_manuscript(project, leased.manuscript_id)
        body_chars = len(manuscript_text(project, row))
        payloads: list[PaperReviewFinding] = []
        for f in findings:
            if not 0 <= f.start < f.end <= body_chars:
                raise _refuse("quote_span", "a non-empty range inside the manuscript")
            if f.start < leased.start or f.end > leased.end:
                raise _refuse("quote_span", "inside the leased segment")
            _no_echo(project, row, "rationale", f.rationale)
            _no_echo(project, row, "fix", f.fix)
            try:
                payloads.append(
                    PaperReviewFinding(
                        finding_id=project.ids.new("prf"),
                        run_id=leased.run_id,
                        segment_id=leased.segment_id,
                        kind=f.kind,
                        severity=f.severity,
                        quote_span=(f.start, f.end),
                        rationale=f.rationale,
                        fix=f.fix or None,
                    )
                )
            except ValidationError as exc:
                raise _issues(exc) from None
        ids = [p.finding_id for p in payloads]
        project.record(
            [
                *(
                    project.events.make(
                        "paper_review.finding",
                        p,
                        actor,
                        refs=[p.finding_id, p.run_id, p.segment_id],
                        input_blob=task.content_blob,
                    )
                    for p in payloads
                ),
                project.events.make(
                    "task.completed",
                    TaskCompleted(task_id=task_id, result_refs=tuple(ids)),
                    actor,
                    refs=(task_id,),
                    input_blob=task.content_blob,
                ),
            ]
        )
        return ids


def _issues(exc: ValidationError) -> FactoryValidationError:
    """A model's refusal as issues. Pydantic's `msg` states the rule, not the input."""
    return FactoryValidationError(
        [
            ValidationIssue(".".join(str(p) for p in e["loc"]) or "finding", str(e["msg"]))
            for e in exc.errors()
        ]
    )


def paperreview_synthesis_record(
    project: Project,
    run_id: str,
    actions: Sequence[SynthesisEntry],
    *,
    actor: Actor,
) -> int:
    """Record what the synthesis does with the run's findings and return the number of actions.
    Refused, with nothing written: an actor that is not a reviewer-skill agent outside a pass
    (`actor`, `skill`, `session`); an unknown or unsegmented run (`run_id`); a run already
    synthesized (`run_id`); a pass task of the run not completed (`run_id`); a session that
    ever held a pass of the run or wrote a finding of it (`session`); no action or too
    many (`actions`); an action naming a finding not of the run, or a merge whose target is not
    kept (`actions`); a rationale that copies the manuscript (`rationale`). The finding ids
    are the `input_blob`."""
    with project.index.exclusive(), entering():
        project.index.sync()
        _require_reviewer(project, actor)
        run = require_run(project, run_id)
        refuse_blocked(run)
        if not run.segmented:
            raise _refuse("run_id", "the run is not segmented")
        with project.index.connect() as conn:
            if conn.execute(
                text("SELECT 1 FROM paper_synthesis WHERE run_id = :r LIMIT 1"), {"r": run_id}
            ).first():
                raise _refuse("run_id", "the run is synthesized")
            open_pass = conn.execute(
                text(
                    "SELECT 1 FROM tasks WHERE kind = :k AND status != 'completed' "
                    "AND refs LIKE :like LIMIT 1"
                ),
                {"k": PAPER_REVIEW_SEGMENT_TASK_KIND, "like": f'%"{run_id}"%'},
            ).first()
            found = conn.execute(
                text("SELECT finding_id, session FROM paper_findings WHERE run_id = :r"),
                {"r": run_id},
            ).all()
        if open_pass is not None:
            raise _refuse("run_id", "a pass of the run is not completed")
        if actor.session in _run_sessions(project, run_id):
            raise _refuse("session", "a synthesis is of a session that reviewed nothing of the run")
        if not actions or len(actions) > MAX_ACTIONS:
            raise _refuse("actions", f"from 1 to {MAX_ACTIONS} actions")
        known = {str(r[0]) for r in found}
        if any(a.finding_id not in known or (a.into and a.into not in known) for a in actions):
            raise _refuse("actions", "findings of this run only")
        row = require_manuscript(project, run.manuscript_id)
        for a in actions:
            _no_echo(project, row, "rationale", a.rationale)
        try:
            payload = PaperReviewSynthesized(run_id=run_id, actions=list(actions))
        except ValidationError as exc:
            raise _issues(exc) from None
        blob = project.blobs.put_json({"run_id": run_id, "findings": list(sorted(known))})
        project.record(
            [
                project.events.make(
                    "paper_review.synthesized",
                    payload,
                    actor,
                    refs=[run_id, *sorted(a.finding_id for a in actions)],
                    input_blob=blob,
                )
            ]
        )
        return len(actions)


def refuse_reviewer_view(project: Project, run_id: str, session: str) -> None:
    """Refuse the report of a run to a session that wrote a finding of it or ever held one of its
    passes: a reviewer does not see the other passes' findings (independence of the passes, R-131).
    Refused with the field `session`. Read-only."""
    project.index.sync()
    with project.index.connect() as conn:
        wrote = conn.execute(
            text("SELECT 1 FROM paper_findings WHERE run_id = :r AND session = :s LIMIT 1"),
            {"r": run_id, "s": session},
        ).first()
    if wrote is not None or session in _run_sessions(project, run_id):
        raise _refuse("session", "a reviewer of the run does not read its report")


__all__ = [
    "FindingProposal",
    "paperreview_next",
    "paperreview_read",
    "paperreview_record",
    "paperreview_synthesis_record",
    "refuse_reviewer_view",
]
