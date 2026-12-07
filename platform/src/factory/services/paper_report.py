"""The report of a paper review run (slice R, plans R-D and R-C).

Declares: `paper_report`, `paper_report_text`.

Invariants:
- The report is derived from the projection alone and holds no text of the manuscript: findings by
  severity and then location, a coverage block and the counts of the manuscript's verification
  tables (R-C, no new event).
- No score, no recommendation and no verdict on the manuscript (R-141). `severity` grades a finding.
- Deterministic: findings sort by (severity rank, span start, span end, finding id), merged ids and
  dropped ids sort, and the text is the model's JSON, so one log gives one byte string (R-132).
- Ingest flags and their confirmation are listed (R-144), as counts and offsets. Parse problems
  are listed from the manuscript service, which records none: the report says `none recorded`.
- Unresolved cited keys are listed as `derived_findings` of kind `reference`: keys and sentence
  ordinals only, marked derived, counted apart from the reviewers' findings.
- The grounding block lists, per looked-up term, the corpus works the manuscript does not cite
  (id, title, year from the work record) and the fixed wording `not in this corpus` for a term
  with none, then the fixed sentence on absence with the searched sources and dates of the latest
  lookup. It creates no finding. A term looked up again is shown by its latest lookup.
- A synthesis never deletes a finding: kept findings are listed, merged ones sit under their
  target, dropped ones are listed by id. Before a synthesis every finding is `pending`.
"""

from __future__ import annotations

import json
from collections import Counter

from sqlalchemy import text

from factory.model.manuscripts import CitationState
from factory.model.paper_reviews import (
    ABSENCE_NOTICE,
    DerivedFinding,
    FindingKind,
    GroundedWork,
    PaperReport,
    ReportCoverage,
    ReportFinding,
    ReportGroundedTerm,
    ReportGrounding,
    ReportIngest,
    RunRow,
    Severity,
    SynthesisAction,
)
from factory.model.task import PAPER_REVIEW_SEGMENT_TASK_KIND, TaskStatus
from factory.services.context import Project
from factory.services.manuscript_report import manuscript_report
from factory.services.manuscripts import citation_rows, sentence_rows
from factory.services.paper_ground import described_works
from factory.services.paper_reviews import list_segments, require_run

_RANK = {Severity.CRITICAL: 0, Severity.MAJOR: 1, Severity.MINOR: 2}


def passes_of(project: Project, run_id: str) -> tuple[int, int]:
    """The passes of the run done and open, from its tasks."""
    with project.index.connect() as conn:
        rows = conn.execute(
            text("SELECT status, refs FROM tasks WHERE kind = :k AND refs LIKE :like"),
            {"k": PAPER_REVIEW_SEGMENT_TASK_KIND, "like": f'%"{run_id}"%'},
        ).all()
    done = open_ = 0
    for status, refs in rows:
        try:
            named = json.loads(str(refs))
        except ValueError:
            continue
        if not named or named[0] != run_id:
            continue
        if status == TaskStatus.COMPLETED.value:
            done += 1
        else:
            open_ += 1
    return done, open_


def paper_report(project: Project, run_id: str) -> PaperReport:
    """The report of a run. Refused, with nothing written, for an unknown run (`run_id`)."""
    project.index.sync()
    run = require_run(project, run_id)
    if run.blocked:
        return _blocked_report(project, run_id, run)
    segments = list_segments(project, run_id)
    labels = {s.segment_id: s.label for s in segments}
    with project.index.connect() as conn:
        found = conn.execute(
            text(
                "SELECT finding_id, segment_id, kind, severity, span_start, span_end, rationale, "
                "fix FROM paper_findings WHERE run_id = :r ORDER BY finding_id"
            ),
            {"r": run_id},
        ).all()
        acted = conn.execute(
            text(
                'SELECT finding_id, action, "into", severity FROM paper_synthesis '
                "WHERE run_id = :r ORDER BY finding_id"
            ),
            {"r": run_id},
        ).all()
        gaps_json = conn.execute(
            text("SELECT gaps FROM paper_runs WHERE run_id = :r"), {"r": run_id}
        ).scalar_one()
        overrides = int(
            conn.execute(
                text("SELECT COUNT(*) FROM paper_segments WHERE run_id = :r AND overridden = 1"),
                {"r": run_id},
            ).scalar_one()
        )
    actions = {str(a[0]): (SynthesisAction(str(a[1])), a[2], a[3]) for a in acted}
    synthesized = bool(actions)
    merged_into: dict[str, list[str]] = {}
    regrades: dict[str, list[Severity]] = {}
    for fid, (kind_, into, sev) in actions.items():
        if kind_ is SynthesisAction.MERGE and into is not None:
            merged_into.setdefault(str(into), []).append(fid)
            if sev is not None:
                regrades.setdefault(str(into), []).append(Severity(str(sev)))
        elif kind_ is SynthesisAction.KEEP and sev is not None:
            regrades.setdefault(fid, []).append(Severity(str(sev)))
    listed: list[ReportFinding] = []
    dropped: list[str] = []
    n_merged = 0
    for r in found:
        fid = str(r[0])
        action = actions.get(fid)
        if action is not None and action[0] is SynthesisAction.DROP:
            dropped.append(fid)
            continue
        if action is not None and action[0] is SynthesisAction.MERGE:
            n_merged += 1
            continue
        named = regrades.get(fid)
        regrade = min(named, key=lambda v: _RANK[v]) if named else None
        listed.append(
            ReportFinding(
                finding_id=fid,
                segment_id=str(r[1]),
                segment_label=labels.get(str(r[1]), ""),
                kind=FindingKind(str(r[2])),
                severity=Severity(str(regrade if regrade is not None else r[3])),
                span_start=int(r[4]),
                span_end=int(r[5]),
                rationale=str(r[6]),
                fix=None if r[7] is None else str(r[7]),
                status="kept" if action is not None else "pending",
                merged=sorted(merged_into.get(fid, [])),
            )
        )
    listed.sort(key=lambda f: (_RANK[f.severity], f.span_start, f.span_end, f.finding_id))
    done, open_ = passes_of(project, run_id)
    gaps: list[tuple[int, int]] = (
        [] if gaps_json is None else [(int(a), int(b)) for a, b in json.loads(str(gaps_json))]
    )
    kept = sum(1 for f in listed if f.status == "kept")
    derived = _derived_references(project, run.manuscript_id)
    coverage = ReportCoverage(
        segments=len(segments),
        body_chars=run.body_chars,
        covered=run.covered,
        gaps=gaps,
        passes_done=done,
        passes_open=open_,
        findings=len(found),
        kept=kept,
        merged=n_merged,
        dropped=len(dropped),
        pending=len(listed) - kept,
        parse_problems=["none recorded"],
        tier_overrides=overrides,
        derived_references=len(derived),
    )
    return PaperReport(
        run_id=run_id,
        manuscript_id=run.manuscript_id,
        mode=run.mode,
        horizon=run.horizon,
        synthesized=synthesized,
        findings=listed,
        dropped=sorted(dropped),
        coverage=coverage,
        grounding=_grounding(project, run_id, run.manuscript_id),
        ingest=ReportIngest(flags=run.flags, confirmed=run.confirmed),
        derived_findings=derived,
    )


def _blocked_report(project: Project, run_id: str, run: RunRow) -> PaperReport:
    """The report of a run whose flags no human confirmed: the flags block and the coverage counts
    only, nothing derived from the manuscript (no citation keys, no findings)."""
    done, open_ = passes_of(project, run_id)
    return PaperReport(
        run_id=run_id,
        manuscript_id=run.manuscript_id,
        mode=run.mode,
        horizon=run.horizon,
        synthesized=False,
        findings=[],
        dropped=[],
        coverage=ReportCoverage(
            segments=0,
            body_chars=run.body_chars,
            covered=run.covered,
            gaps=[],
            passes_done=done,
            passes_open=open_,
            findings=0,
            kept=0,
            merged=0,
            dropped=0,
            pending=0,
        ),
        grounding=ReportGrounding(verdicts={}, unresolved_citations=0),
        ingest=ReportIngest(flags=run.flags, confirmed=run.confirmed),
        derived_findings=[],
    )


def _derived_references(project: Project, manuscript_id: str) -> list[DerivedFinding]:
    """The cited keys that did not resolve, each with the ordinals of the sentences citing it:
    ids and ordinals, no text. Derived from the tables, not reviewer-written."""
    cited: dict[str, list[int]] = {}
    for sentence in sentence_rows(project, manuscript_id):
        for key in sentence.keys:
            cited.setdefault(key, []).append(sentence.ordinal)
    return [
        DerivedFinding(
            kind=FindingKind.REFERENCE,
            key=key,
            state=c.state.value,
            sentence_ordinals=cited.get(key, []),
        )
        for key, c in citation_rows(project, manuscript_id).items()
        if c.state is CitationState.UNRESOLVED
    ]


def _grounded_terms(
    project: Project, run_id: str
) -> tuple[list[ReportGroundedTerm], dict[str, str]]:
    """The latest lookup of each term of the run, in the order first looked up, and the corpus
    horizon of the latest lookup."""
    with project.index.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT term, work_ids, statement, horizon FROM paper_groundings "
                "WHERE run_id = :r ORDER BY event_id, ordinal"
            ),
            {"r": run_id},
        ).all()
    latest: dict[str, tuple[list[str], str | None]] = {}
    horizon: dict[str, str] = {}
    for term, work_ids, statement, horizon_json in rows:
        key = str(term).casefold()
        latest[key] = (
            [str(w) for w in json.loads(str(work_ids))],
            None if statement is None else str(statement),
        )
        horizon = {str(s): str(d) for s, d in json.loads(str(horizon_json)).items()}
    first = list(dict.fromkeys(str(r[0]).casefold() for r in rows))
    names = {str(r[0]).casefold(): str(r[0]) for r in rows}
    terms = [
        ReportGroundedTerm(
            term=names[k],
            works=[
                GroundedWork(work_id=w.work_id, title=w.title, year=w.year)
                for w in described_works(project, latest[k][0])
            ],
            statement=latest[k][1],
        )
        for k in first
    ]
    return terms, horizon


def _grounding(project: Project, run_id: str, manuscript_id: str) -> ReportGrounding:
    """The manuscript's verification verdicts and unresolved citations, read from the tables
    `manuscript_verify` and `resolve_citations` already fill, and the run's grounding lookups."""
    verdicts = manuscript_report(project, manuscript_id).verdicts
    unresolved = sum(
        1
        for c in citation_rows(project, manuscript_id).values()
        if c.state is CitationState.UNRESOLVED
    )
    terms, horizon = _grounded_terms(project, run_id)
    notice = None
    if terms:
        searched = "; ".join(f"{s} {d}" for s, d in sorted(horizon.items())) or "none recorded"
        notice = f"{ABSENCE_NOTICE} {searched}"
    return ReportGrounding(
        verdicts=dict(sorted(Counter(verdicts).items())),
        unresolved_citations=unresolved,
        terms=terms,
        searched=dict(sorted(horizon.items())),
        notice=notice,
    )


def paper_report_text(project: Project, run_id: str) -> str:
    """The report as JSON text, byte-identical for one log."""
    return paper_report(project, run_id).model_dump_json(indent=2)
