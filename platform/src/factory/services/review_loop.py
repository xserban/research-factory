"""The conductor's review loop (plan 2026-11-28-review-loops).

A loop step (`LOOP_STEPS`) alternates its proposer and a reviewer session (the step's `verifier`
role). The reviewer records one verdict per round (`record_verdict`); after a `revise` verdict the
proposer runs again and answers each blocking finding (`record_reply`) before the next review.

Invariants:
- Rounds and finding ids (`R<round>.F<k>`) are numbered by the platform, and the step's output is
  fingerprinted by the platform when a verdict is recorded; none of them is typed by an agent.
- A verdict is accepted only while the conductor's open run is the reviewer of a loop step, and
  once per reviewer run; a reply only while its open run is that step's proposer, once per round,
  and it must answer every blocking finding of the last verdict. Refusals write nothing.
- The end of the loop (`loop_end`) is computed from the verdicts alone: `accept`; round
  `MAX_ROUNDS`; no progress (every blocking finding repeats a blocking finding of the round before
  and there are no fewer); or a fingerprint equal to an earlier round's (`repeat`).
- No projection table: the state is read from the log, as the conductor's is.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from factory.errors import FactoryValidationError, ValidationIssue
from factory.events.envelope import Actor
from factory.events.reader import read_typed
from factory.model.base import StrictModel
from factory.model.conductor import ReviewEndReason, ReviewOutcome
from factory.model.review_loop import (
    Finding,
    FindingInput,
    Reply,
    ReviewReleased,
    ReviewReplyRecorded,
    ReviewVerdictRecorded,
    Verdict,
)
from factory.services.context import Project

LOOP_STEPS: Final = {"frame": "review-frame", "write": "review-write"}
"""The steps with a review loop and the runner stage of each one's reviewer."""
MAX_ROUNDS: Final = 5
CONTINUE_TIERS: Final = ("brief", "deep")
"""Tiers whose conductor continues past a loop that escaped with blocking findings open (they are
labelled in the output); at other tiers the conductor pauses with `review-disputed`."""
EVENT_TYPES: Final = ("review.verdict_recorded", "review.reply_recorded", "review.released")


def is_loop_step(stage_id: str) -> bool:
    return stage_id.split(":", 1)[0] in LOOP_STEPS


def _refuse(field: str, reason: str) -> FactoryValidationError:
    return FactoryValidationError([ValidationIssue(field, reason)])


# ----------------------------------------------------------------------------- fingerprints


def fingerprint(project: Project, stage_id: str) -> str:
    """The sha256 of the loop step's output as the platform reads it now
    (`review_output.output_fingerprint`)."""
    from factory.services.review_output import output_fingerprint

    return output_fingerprint(project, stage_id)


# ------------------------------------------------------------------------------- the record


def verdict_events(
    project: Project, conductor_id: str, step: int
) -> list[tuple[str, ReviewVerdictRecorded]]:
    """The verdicts of a step's loop with their event ids, in log order (agent acts only)."""
    out = [
        (e.id, ReviewVerdictRecorded.model_validate(e.payload))
        for e in read_typed(project.paths.events_dir, project.catalog, ("review.verdict_recorded",))
        if e.actor.kind == "agent"
    ]
    return [(i, v) for i, v in out if v.conductor_id == conductor_id and v.step == step]


def verdicts(project: Project, conductor_id: str, step: int) -> list[ReviewVerdictRecorded]:
    return [v for _, v in verdict_events(project, conductor_id, step)]


def released(project: Project, conductor_id: str, step: int) -> bool:
    """Whether a human released the step's escaped loop (`review.released`)."""
    return any(
        e.actor.kind == "human"
        and e.payload["conductor_id"] == conductor_id
        and e.payload["step"] == step
        for e in read_typed(project.paths.events_dir, project.catalog, ("review.released",))
    )


def replies(project: Project, conductor_id: str, step: int) -> list[ReviewReplyRecorded]:
    out = [
        ReviewReplyRecorded.model_validate(e.payload)
        for e in read_typed(project.paths.events_dir, project.catalog, ("review.reply_recorded",))
        if e.actor.kind == "agent"
    ]
    return [r for r in out if r.conductor_id == conductor_id and r.step == step]


@dataclass(frozen=True)
class LoopEnd:
    outcome: ReviewOutcome
    reason: ReviewEndReason
    rounds: int
    open_findings: tuple[str, ...]


def _blocking(v: ReviewVerdictRecorded) -> list[Finding]:
    return [f for f in v.findings if f.severity == "blocking"]


def loop_end(recorded: Sequence[ReviewVerdictRecorded]) -> LoopEnd | None:
    """Whether the loop has ended after the verdicts so far; None while it goes on (or before the
    first verdict)."""
    if not recorded:
        return None
    last = recorded[-1]
    rounds = len(recorded)
    if last.verdict == "accept":
        return LoopEnd("accepted", "accepted", rounds, ())
    open_ids = tuple(f.finding_id for f in _blocking(last))
    if rounds >= MAX_ROUNDS:
        return LoopEnd("escaped", "max-rounds", rounds, open_ids)
    if any(v.fingerprint == last.fingerprint for v in recorded[:-1]):
        return LoopEnd("escaped", "repeat", rounds, open_ids)
    if rounds >= 2:
        before = {f.finding_id for f in _blocking(recorded[-2])}
        now = _blocking(last)
        if len(now) >= len(before) and all(f.repeats in before for f in now):
            return LoopEnd("escaped", "no-progress", rounds, open_ids)
    return None


# ---------------------------------------------------------------------------------- writing


def _require_agent(actor: Actor) -> None:
    if actor.kind != "agent":
        raise _refuse("actor", "only an agent session records a review act")


def record_verdict(
    project: Project,
    actor: Actor,
    verdict: Verdict,
    findings: Sequence[FindingInput],
    summary: str,
) -> ReviewVerdictRecorded:
    """Record the reviewer's verdict of the open round. Refused, nothing written, outside a
    reviewer run of a loop step, a second time in one run, an ended loop, or a `repeats` naming
    no earlier finding."""
    from factory.services import conductor

    _require_agent(actor)
    with project.writing():
        run = conductor.open_role_run(project)
        if run is None or run.role != "verifier" or not is_loop_step(run.stage_id):
            raise _refuse("run", "no reviewer run of a loop step is open")
        recorded = verdict_events(project, run.conductor_id, run.step)
        if any(event_id > run.started_event_id for event_id, _ in recorded):
            raise _refuse("run", "this reviewer run has already recorded its verdict")
        done = [v for _, v in recorded]
        if loop_end(done) is not None:
            raise _refuse("run", "the review loop of this step has ended")
        earlier = {f.finding_id for v in done for f in v.findings}
        stray = sorted({f.repeats for f in findings if f.repeats and f.repeats not in earlier})
        if stray:
            raise _refuse("findings", f"repeats names no earlier finding: {', '.join(stray)}")
        number = len(done) + 1
        try:
            payload = ReviewVerdictRecorded(
                conductor_id=run.conductor_id,
                step=run.step,
                stage_id=run.stage_id,
                round=number,
                verdict=verdict,
                findings=tuple(
                    Finding(finding_id=f"R{number}.F{k}", **f.model_dump())
                    for k, f in enumerate(findings, start=1)
                ),
                summary=summary,
                fingerprint=fingerprint(project, run.stage_id),
            )
        except ValueError as exc:
            raise _refuse("verdict", str(exc).splitlines()[-1]) from exc
        blob = project.blobs.put_json(payload.model_dump(mode="json"))
        project.record(
            [project.events.make("review.verdict_recorded", payload, actor, input_blob=blob)]
        )
    return payload


def record_reply(project: Project, actor: Actor, answers: Sequence[Reply]) -> ReviewReplyRecorded:
    """Record the proposer's answers to the last `revise` verdict of its step. Refused, nothing
    written, outside a proposer run of a loop step, with no `revise` verdict to answer, a second
    time for one round, an id not in that verdict, or a blocking finding left unanswered."""
    from factory.services import conductor

    _require_agent(actor)
    with project.writing():
        run = conductor.open_role_run(project)
        if run is None or run.role != "proposer" or not is_loop_step(run.stage_id):
            raise _refuse("run", "no proposer run of a loop step is open")
        done = verdicts(project, run.conductor_id, run.step)
        if not done or done[-1].verdict != "revise":
            raise _refuse("run", "there is no revise verdict to answer")
        last = done[-1]
        if any(r.round == last.round for r in replies(project, run.conductor_id, run.step)):
            raise _refuse("replies", f"round {last.round} is already answered")
        known = {f.finding_id for f in last.findings}
        unknown = sorted({a.finding_id for a in answers} - known)
        if unknown:
            raise _refuse("replies", f"not findings of round {last.round}: {', '.join(unknown)}")
        missing = [f.finding_id for f in _blocking(last) if f.finding_id not in
                   {a.finding_id for a in answers}]  # fmt: skip
        if missing:
            raise _refuse("replies", f"blocking findings unanswered: {', '.join(missing)}")
        payload = ReviewReplyRecorded(
            conductor_id=run.conductor_id, step=run.step, round=last.round, replies=tuple(answers)
        )
        blob = project.blobs.put_json(payload.model_dump(mode="json"))
        project.record(
            [project.events.make("review.reply_recorded", payload, actor, input_blob=blob)]
        )
    return payload


# ------------------------------------------------------------------------------------- view


class ReviewView(StrictModel):
    conductor_id: str | None
    step: int | None
    stage_id: str | None
    max_rounds: int = MAX_ROUNDS
    verdicts: tuple[ReviewVerdictRecorded, ...] = ()
    replies: tuple[ReviewReplyRecorded, ...] = ()
    ended: str | None = None
    """`<outcome>: <reason>` once the loop has ended."""


def revision_brief(project: Project, conductor_id: str, step: int) -> str | None:
    """The prompt text that tells a loop step's proposer it is revising (shakedown la-brief-8): the
    round, the last verdict's findings with ids and text, and what ends the run. None when the last
    verdict is not `revise` (a first round, or a loop that ended)."""
    done = verdicts(project, conductor_id, step)
    if not done or done[-1].verdict != "revise" or loop_end(done) is not None:
        return None
    last = done[-1]
    lines = [
        f"This run is a revision: round {last.round + 1} of the review loop of step "
        f"`{last.stage_id}`. The reviewer's round-{last.round} verdict is `revise`: {last.summary}",
        "",
        "Findings (read them in full with `review_view`):",
    ]
    lines += [f"- {f.finding_id} [{f.severity}] {f.target}: {f.text}" for f in last.findings]
    lines += [
        "",
        "Change the step's output to address each blocking finding: revise, add or retract what "
        "the finding names with the step's own tools (for a draft: rewrite, add or retract "
        "sentences; a section a finding says is missing is added to the outline or written into "
        "the nearest section). Address the minor findings where it costs little. An empty work "
        "queue does not end this run: the revision is the work. Then answer every blocking "
        "finding with `review_reply` (`addressed`, saying what changed, or `declined`, saying "
        "why), and stop.",
    ]
    return "\n".join(lines)


def review_view(project: Project) -> ReviewView:
    """The review loop of the conductor's current loop step: its verdicts and replies so far."""
    from factory.services import conductor

    run = conductor.open_role_run(project)
    if run is None or not is_loop_step(run.stage_id):
        return ReviewView(conductor_id=None, step=None, stage_id=None)
    done = verdicts(project, run.conductor_id, run.step)
    end = loop_end(done)
    return ReviewView(
        conductor_id=run.conductor_id,
        step=run.step,
        stage_id=run.stage_id,
        verdicts=tuple(done),
        replies=tuple(replies(project, run.conductor_id, run.step)),
        ended=None if end is None else f"{end.outcome}: {end.reason}",
    )


def release(project: Project, actor: Actor, note: str) -> ReviewReleased:
    """A human releases the escaped loop at which the conductor paused (`review-disputed`): the
    run continues with the findings open and labelled. Refused, nothing written, for a non-human
    actor or when no escaped loop holds the conductor."""
    from factory.services import conductor

    if actor.kind != "human":
        raise _refuse("actor", "only a human releases a disputed review")
    with project.writing():
        held = conductor.disputed_step(project)
        if held is None:
            raise _refuse("conductor", "no review loop holds the conductor")
        payload = ReviewReleased(
            conductor_id=held[0], step=held[1], note=note.strip() or "released"
        )
        project.record([project.events.make("review.released", payload, actor)])
    return payload


def review_lines(project: Project) -> list[str]:
    """The level-statement lines of the review loops that ended (`conductor.review_ended`): one per
    loop, with each open blocking finding and its text, and a line saying the protocol gates did
    not bind where the tier unbinds them."""
    from factory.model.conductor import ConductorReviewEnded
    from factory.services.conductor import TIER_UNBOUND_GATES
    from factory.services.project import project_levels

    lines: list[str] = []
    ended = [
        ConductorReviewEnded.model_validate(e.payload)
        for e in read_typed(project.paths.events_dir, project.catalog, ("conductor.review_ended",))
        if e.actor.kind == "system"
    ]
    for end in ended:
        rounds = f"{end.rounds} round{'s' if end.rounds > 1 else ''}"
        if end.outcome == "accepted":
            lines.append(f"agent review of {end.stage_id}: accepted after {rounds}")
            continue
        texts = {
            f.finding_id: f"{f.target}: {f.text}"
            for v in verdicts(project, end.conductor_id, end.step)
            for f in v.findings
        }
        open_text = "; ".join(f"{i} ({texts.get(i, '')})" for i in end.open_findings)
        lines.append(
            f"agent review of {end.stage_id}: ended without agreement ({end.reason}) after "
            f"{rounds}; blocking findings left open: {open_text}"
        )
    tier = project_levels(project).tier
    if ended and tier is not None and TIER_UNBOUND_GATES.get(tier.value):
        lines.append(
            f"protocol gates do not bind a {tier.value} review: no person confirmed the protocol"
        )
    return lines
