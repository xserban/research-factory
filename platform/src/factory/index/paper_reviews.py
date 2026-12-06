"""Projection of paper review runs (slice R, plan R-A).

`paper_runs` keeps one row per run, `paper_segments` its segments, `paper_findings` the located
findings and `paper_synthesis` what the synthesis did with each. Nothing here holds a manuscript's
text and nothing reads the library, so a rebuild on another computer folds the same rows.

An act is folded only when it is consistent with what the services enforce; an event that fails
this stays in the log and changes nothing (no service writes one, so it was written by hand):
- A run is folded from a human, for a known manuscript and a fresh run id.
- A segmentation is folded from an agent of the skill `rf-paper-review`, for a known run with none
  yet and segment ids not used before.
- A finding is folded from an agent of that skill, for a segmented run, a segment of that run, a
  span inside the segment and a fresh finding id.
- A confirmation is folded from a human, for a run with flags not yet confirmed (R-144).
- A tier override is folded from a human, for a segment of a known run none of whose tasks was
  claimed, and sets the segment's tier.
- A segmentation, finding or synthesis of a run with unconfirmed flags is not folded.
- A grounding lookup is folded from an agent of that skill, for a known run not blocked by
  unconfirmed flags, with a fresh event; the latest lookup of a term is the one in force.
- A synthesis is folded from an agent of that skill, for a segmented run with none yet and every
  pass task completed, naming only findings of the run, from a session that never held a pass of
  the run and wrote none of its findings (R-131).
- A finding of a run already synthesized is not folded.

Handlers are total: an event naming an unknown run changes nothing, never raises. A fold is atomic:
its writes run in a savepoint, so a failure half way leaves nothing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy import Column, Index, Integer, MetaData, String, Table, select, update
from sqlalchemy import text as sql
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from factory.errors import FactoryError
from factory.events.envelope import Event
from factory.index.projection import Handler
from factory.model.paper_reviews import (
    REVIEW_SKILL,
    PaperReviewConfirmed,
    PaperReviewFinding,
    PaperReviewGrounded,
    PaperReviewOpened,
    PaperReviewSegmented,
    PaperReviewSynthesized,
    PaperReviewTierSet,
)


@dataclass(frozen=True)
class PaperReviewTables:
    runs: Table
    segments: Table
    findings: Table
    synthesis: Table
    groundings: Table
    passholders: Table


def paper_review_tables(metadata: MetaData) -> PaperReviewTables:
    runs = Table(
        "paper_runs",
        metadata,
        Column("run_id", String, primary_key=True),
        Column("manuscript_id", String, nullable=False),
        Column("mode", String, nullable=False),
        Column("confidential", Integer, nullable=False),
        Column("horizon", String, nullable=False),
        Column("segmented", Integer, nullable=False),
        Column("body_chars", Integer),
        Column("covered", Integer),
        Column("gaps", String),
        Column("flags", String),
        Column("confirmed", Integer, nullable=False, default=0),
        Column("event_id", String, nullable=False),
        Index("ix_paper_runs_manuscript", "manuscript_id"),
    )
    segments = Table(
        "paper_segments",
        metadata,
        Column("segment_id", String, primary_key=True),
        Column("run_id", String, nullable=False),
        Column("ordinal", Integer, nullable=False),
        Column("char_start", Integer, nullable=False),
        Column("char_end", Integer, nullable=False),
        Column("tier", String, nullable=False),
        Column("label", String, nullable=False),
        Column("overridden", Integer, nullable=False, default=0),
        Column("event_id", String, nullable=False),
        Index("ix_paper_segments_run", "run_id", "ordinal"),
    )
    findings = Table(
        "paper_findings",
        metadata,
        Column("finding_id", String, primary_key=True),
        Column("run_id", String, nullable=False),
        Column("segment_id", String, nullable=False),
        Column("kind", String, nullable=False),
        Column("severity", String, nullable=False),
        Column("span_start", Integer, nullable=False),
        Column("span_end", Integer, nullable=False),
        Column("rationale", String, nullable=False),
        Column("fix", String),
        Column("session", String, nullable=False),
        Column("model", String),
        Column("event_id", String, nullable=False),
        Index("ix_paper_findings_run", "run_id"),
    )
    synthesis = Table(
        "paper_synthesis",
        metadata,
        Column("run_id", String, primary_key=True),
        Column("finding_id", String, primary_key=True),
        Column("action", String, nullable=False),
        Column("into", String),
        Column("severity", String),
        Column("rationale", String, nullable=False),
        Column("session", String, nullable=False),
        Column("event_id", String, nullable=False),
    )
    groundings = Table(
        "paper_groundings",
        metadata,
        Column("event_id", String, primary_key=True),
        Column("run_id", String, nullable=False),
        Column("term", String, nullable=False),
        Column("ordinal", Integer, primary_key=True),
        Column("work_ids", String, nullable=False),
        Column("statement", String),
        Column("horizon", String, nullable=False),
        Column("session", String, nullable=False),
        Index("ix_paper_groundings_run", "run_id", "event_id", "ordinal"),
    )
    passholders = Table(
        "paper_passholders",
        metadata,
        Column("run_id", String, primary_key=True),
        Column("session", String, primary_key=True),
    )
    return PaperReviewTables(runs, segments, findings, synthesis, groundings, passholders)


def paper_review_handlers(t: PaperReviewTables) -> dict[str, Handler]:
    return {
        "paper_review.opened": _total(_opened(t)),
        "paper_review.segmented": _total(_segmented(t)),
        "paper_review.finding": _total(_finding(t)),
        "paper_review.synthesized": _total(_synthesized(t)),
        "paper_review.grounded": _total(_grounded(t)),
        "paper_review.confirmed": _total(_confirmed(t)),
        "paper_review.tier_set": _total(_tier_set(t)),
    }


def paper_pass_claim_handler(t: PaperReviewTables) -> Handler:
    """Chained after the task fold of `task.claimed`: a session that took a pass task of a run holds
    the run's passes for good (released, expired or completed), which the synthesis excludes."""

    def claimed(conn: Connection, event: Event) -> None:
        try:
            with conn.begin_nested():
                task_id = str(event.payload.get("task_id"))
                row = conn.execute(
                    sql(
                        "SELECT refs, claim_session FROM tasks "
                        "WHERE task_id = :t AND kind = 'paper_review_segment'"
                    ),
                    {"t": task_id},
                ).first()
                if row is None or row[1] != event.actor.session:
                    return
                try:
                    named = json.loads(str(row[0]))
                except ValueError:
                    return
                for ref in named if isinstance(named, list) else []:
                    if (
                        conn.execute(
                            select(t.runs.c.run_id).where(t.runs.c.run_id == str(ref))
                        ).first()
                        and not conn.execute(
                            select(t.passholders.c.run_id).where(
                                t.passholders.c.run_id == str(ref),
                                t.passholders.c.session == event.actor.session,
                            )
                        ).first()
                    ):
                        conn.execute(
                            t.passholders.insert().values(
                                run_id=str(ref), session=event.actor.session
                            )
                        )
        except SQLAlchemyError:
            return

    return claimed


def run_sessions(conn: Connection, t: PaperReviewTables, run_id: str) -> set[str]:
    """Sessions that ever held a pass of the run or wrote a finding of it."""
    rows = conn.execute(
        select(t.passholders.c.session).where(t.passholders.c.run_id == run_id)
    ).all()
    wrote = conn.execute(select(t.findings.c.session).where(t.findings.c.run_id == run_id)).all()
    return {str(r[0]) for r in rows} | {str(r[0]) for r in wrote}


def open_passes(conn: Connection, run_id: str) -> bool:
    """Whether a pass task of the run is not completed."""
    return (
        conn.execute(
            sql(
                "SELECT 1 FROM tasks WHERE kind = 'paper_review_segment' "
                "AND status != 'completed' AND refs LIKE :like LIMIT 1"
            ),
            {"like": f'%"{run_id}"%'},
        ).first()
        is not None
    )


def _total(handler: Handler) -> Handler:
    """A handler that cannot raise on what a log holds and folds all of an event or nothing."""

    def total(conn: Connection, event: Event) -> None:
        try:
            with conn.begin_nested():
                handler(conn, event)
        except (
            ValueError,
            ArithmeticError,
            KeyError,
            TypeError,
            AttributeError,
            IndexError,
            FactoryError,
            SQLAlchemyError,
        ):
            return

    return total


def _reviewer(event: Event) -> bool:
    return event.actor.kind == "agent" and str(event.actor.skill).startswith(REVIEW_SKILL)


def _segmented_run(t: PaperReviewTables, conn: Connection, run_id: str) -> bool:
    """The run is segmented and not blocked by unconfirmed flags."""
    row = conn.execute(select(t.runs.c.segmented).where(t.runs.c.run_id == run_id)).first()
    return row is not None and bool(row[0]) and not _blocked(t, conn, run_id)


def _blocked(t: PaperReviewTables, conn: Connection, run_id: str) -> bool:
    row = conn.execute(
        select(t.runs.c.flags, t.runs.c.confirmed).where(t.runs.c.run_id == run_id)
    ).first()
    return row is not None and bool(json.loads(row[0] or "[]")) and not row[1]


def _opened(t: PaperReviewTables) -> Handler:
    def opened(conn: Connection, event: Event) -> None:
        p = PaperReviewOpened.model_validate(event.payload)
        if event.actor.kind != "human":
            return
        if not conn.execute(
            sql("SELECT 1 FROM manuscripts WHERE manuscript_id = :m"), {"m": p.manuscript_id}
        ).first():
            return
        if conn.execute(select(t.runs.c.run_id).where(t.runs.c.run_id == p.run_id)).first():
            return
        conn.execute(
            t.runs.insert().values(
                run_id=p.run_id,
                manuscript_id=p.manuscript_id,
                mode=p.mode.value,
                confidential=int(p.confidential),
                horizon=p.horizon,
                segmented=0,
                flags=json.dumps([f.model_dump(mode="json") for f in p.flags]),
                confirmed=0,
                event_id=event.id,
            )
        )

    return opened


def _segmented(t: PaperReviewTables) -> Handler:
    def segmented(conn: Connection, event: Event) -> None:
        p = PaperReviewSegmented.model_validate(event.payload)
        if not _reviewer(event):
            return
        row = conn.execute(select(t.runs.c.segmented).where(t.runs.c.run_id == p.run_id)).first()
        if row is None or row[0] or _blocked(t, conn, p.run_id):
            return
        ids = [s.segment_id for s in p.segments]
        used = select(t.segments.c.segment_id).where(t.segments.c.segment_id.in_(ids))
        if conn.execute(used.limit(1)).first():
            return
        for ordinal, s in enumerate(p.segments, start=1):
            conn.execute(
                t.segments.insert().values(
                    segment_id=s.segment_id,
                    run_id=p.run_id,
                    ordinal=ordinal,
                    char_start=s.start,
                    char_end=s.end,
                    tier=s.tier.value,
                    label=s.label,
                    overridden=0,
                    event_id=event.id,
                )
            )
        conn.execute(
            update(t.runs)
            .where(t.runs.c.run_id == p.run_id)
            .values(
                segmented=1,
                body_chars=p.body_chars,
                covered=p.covered,
                gaps=json.dumps([[g.start, g.end] for g in p.gaps]),
            )
        )

    return segmented


def _finding(t: PaperReviewTables) -> Handler:
    def finding(conn: Connection, event: Event) -> None:
        p = PaperReviewFinding.model_validate(event.payload)
        if not _reviewer(event) or not _segmented_run(t, conn, p.run_id):
            return
        seg = conn.execute(
            select(t.segments.c.char_start, t.segments.c.char_end).where(
                t.segments.c.segment_id == p.segment_id, t.segments.c.run_id == p.run_id
            )
        ).first()
        if seg is None or p.quote_span[0] < seg[0] or p.quote_span[1] > seg[1]:
            return
        if conn.execute(
            select(t.synthesis.c.run_id).where(t.synthesis.c.run_id == p.run_id).limit(1)
        ).first():
            return
        if conn.execute(
            select(t.findings.c.finding_id).where(t.findings.c.finding_id == p.finding_id)
        ).first():
            return
        conn.execute(
            t.findings.insert().values(
                finding_id=p.finding_id,
                run_id=p.run_id,
                segment_id=p.segment_id,
                kind=p.kind.value,
                severity=p.severity.value,
                span_start=p.quote_span[0],
                span_end=p.quote_span[1],
                rationale=p.rationale,
                fix=p.fix,
                session=event.actor.session,
                model=event.actor.model,
                event_id=event.id,
            )
        )

    return finding


def _synthesized(t: PaperReviewTables) -> Handler:
    def synthesized(conn: Connection, event: Event) -> None:
        p = PaperReviewSynthesized.model_validate(event.payload)
        if not _reviewer(event) or not _segmented_run(t, conn, p.run_id):
            return
        if conn.execute(
            select(t.synthesis.c.run_id).where(t.synthesis.c.run_id == p.run_id).limit(1)
        ).first():
            return
        f = t.findings.c
        rows = conn.execute(select(f.finding_id, f.session).where(f.run_id == p.run_id)).all()
        known = {str(r[0]) for r in rows}
        if event.actor.session in run_sessions(conn, t, p.run_id):
            return
        if open_passes(conn, p.run_id):
            return
        if any(a.finding_id not in known for a in p.actions):
            return
        for a in p.actions:
            conn.execute(
                t.synthesis.insert().values(
                    run_id=p.run_id,
                    finding_id=a.finding_id,
                    action=a.action.value,
                    into=a.into,
                    severity=None if a.severity is None else a.severity.value,
                    rationale=a.rationale,
                    session=event.actor.session,
                    event_id=event.id,
                )
            )

    return synthesized


def _grounded(t: PaperReviewTables) -> Handler:
    def grounded(conn: Connection, event: Event) -> None:
        p = PaperReviewGrounded.model_validate(event.payload)
        if not _reviewer(event):
            return
        known = conn.execute(select(t.runs.c.run_id).where(t.runs.c.run_id == p.run_id)).first()
        if known is None or _blocked(t, conn, p.run_id):
            return
        horizon = json.dumps(dict(sorted(p.horizon.items())))
        for ordinal, g in enumerate(p.terms, start=1):
            conn.execute(
                t.groundings.insert().values(
                    event_id=event.id,
                    run_id=p.run_id,
                    term=g.term,
                    ordinal=ordinal,
                    work_ids=json.dumps(g.work_ids),
                    statement=g.statement,
                    horizon=horizon,
                    session=event.actor.session,
                )
            )

    return grounded


def _confirmed(t: PaperReviewTables) -> Handler:
    def confirmed(conn: Connection, event: Event) -> None:
        p = PaperReviewConfirmed.model_validate(event.payload)
        if event.actor.kind != "human" or not _blocked(t, conn, p.run_id):
            return
        conn.execute(update(t.runs).where(t.runs.c.run_id == p.run_id).values(confirmed=1))

    return confirmed


def _tier_set(t: PaperReviewTables) -> Handler:
    def tier_set(conn: Connection, event: Event) -> None:
        p = PaperReviewTierSet.model_validate(event.payload)
        if event.actor.kind != "human":
            return
        seg = conn.execute(
            select(t.segments.c.segment_id).where(
                t.segments.c.segment_id == p.segment_id, t.segments.c.run_id == p.run_id
            )
        ).first()
        if seg is None:
            return
        claimed = conn.execute(
            sql(
                "SELECT 1 FROM tasks WHERE kind = 'paper_review_segment' AND status != 'open' "
                "AND refs LIKE :like LIMIT 1"
            ),
            {"like": f'%"{p.segment_id}"%'},
        ).first()
        if claimed is not None:
            return
        conn.execute(
            update(t.segments)
            .where(t.segments.c.segment_id == p.segment_id)
            .values(tier=p.tier.value, overridden=1)
        )

    return tier_set
