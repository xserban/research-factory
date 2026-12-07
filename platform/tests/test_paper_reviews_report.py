"""The report of a paper review run (slice R, plans R-D and R-C): derived, deterministic, without a
score."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import text

from factory.model.paper_reviews import (
    FindingKind,
    Severity,
    SynthesisAction,
    SynthesisEntry,
    Tier,
)
from factory.services.context import Project
from factory.services.manuscript_report import manuscript_report
from factory.services.paper_findings import (
    FindingProposal,
    paperreview_next,
    paperreview_record,
    paperreview_synthesis_record,
)
from factory.services.paper_report import paper_report, paper_report_text
from factory.services.paper_reviews import SegmentProposal, record_segmentation
from tests.paper_review_helpers import BODY, opened, reviewer, segmenter, synthesiser

SESSION_A = "01JZ9Q3K5M7N8P0R2S4T6V8W1A"
SESSION_B = "01JZ9Q3K5M7N8P0R2S4T6V8W1B"


def proposal(start: int, end: int, severity: Severity, kind: FindingKind) -> FindingProposal:
    return FindingProposal(kind, severity, start, end, "A reason.", None)


def reviewed(project: Project, tmp_path: Path) -> tuple[str, str, list[str]]:
    """A run with two segments (the first deep) and findings in a mixed order: three from one
    session and one from the other. Returns `(manuscript_id, run_id, finding_ids)`."""
    msc, run = opened(project, tmp_path)
    n = len(BODY)
    record_segmentation(
        project,
        run,
        [SegmentProposal(0, 100, Tier.DEEP, "Intro"), SegmentProposal(100, n, Tier.LIGHT, "Rest")],
        actor=segmenter(),
    )
    ids: list[str] = []
    plan = {
        SESSION_A: [
            proposal(40, 50, Severity.MINOR, FindingKind.CLARITY),
            proposal(10, 20, Severity.MAJOR, FindingKind.STATISTICS),
        ],
        SESSION_B: [proposal(10, 20, Severity.MAJOR, FindingKind.STATISTICS)],
    }
    for session, items in plan.items():
        actor = reviewer(session)
        task = paperreview_next(project, run, actor=actor)
        assert task is not None
        ids += paperreview_record(project, task.task_id, items, actor=actor)
    actor = reviewer(SESSION_A)
    task = paperreview_next(project, run, actor=actor)  # the light segment
    assert task is not None
    ids += paperreview_record(
        project,
        task.task_id,
        [proposal(120, 130, Severity.CRITICAL, FindingKind.CITATION)],
        actor=actor,
    )
    return msc, run, ids


def test_before_a_synthesis_every_finding_is_pending_and_ordered(
    project: Project, tmp_path: Path
) -> None:
    _, run, _ = reviewed(project, tmp_path)
    report = paper_report(project, run)
    assert not report.synthesized
    assert [(f.severity, f.span_start) for f in report.findings] == [
        (Severity.CRITICAL, 120),
        (Severity.MAJOR, 10),
        (Severity.MAJOR, 10),
        (Severity.MINOR, 40),
    ]
    assert {f.status for f in report.findings} == {"pending"}
    c = report.coverage
    assert (c.segments, c.findings, c.pending, c.kept, c.merged, c.dropped) == (2, 4, 4, 0, 0, 0)
    assert (c.passes_done, c.passes_open) == (3, 0)


def test_after_a_synthesis_findings_are_kept_merged_or_dropped(
    project: Project, tmp_path: Path
) -> None:
    _, run, ids = reviewed(project, tmp_path)
    minor, major_a, major_b, critical = ids
    paperreview_synthesis_record(
        project,
        run,
        [
            SynthesisEntry(
                finding_id=major_a,
                action=SynthesisAction.KEEP,
                severity=Severity.CRITICAL,
                rationale="Regraded.",
            ),
            SynthesisEntry(
                finding_id=major_b, action=SynthesisAction.MERGE, into=major_a, rationale="Same."
            ),
            SynthesisEntry(finding_id=minor, action=SynthesisAction.DROP, rationale="Taste."),
            SynthesisEntry(finding_id=critical, action=SynthesisAction.KEEP, rationale="Stands."),
        ],
        actor=synthesiser(),
    )
    report = paper_report(project, run)
    assert report.synthesized
    assert [(f.finding_id, f.severity, f.status) for f in report.findings] == [
        (major_a, Severity.CRITICAL, "kept"),
        (critical, Severity.CRITICAL, "kept"),
    ]
    merged = next(f for f in report.findings if f.finding_id == major_a)
    assert merged.merged == [major_b]
    assert report.dropped == [minor]
    c = report.coverage
    assert (c.findings, c.kept, c.merged, c.dropped, c.pending) == (4, 2, 1, 1, 0)
    project.index.sync()
    with project.index.connect() as conn:  # nothing was deleted
        assert conn.execute(text("SELECT COUNT(*) FROM paper_findings")).scalar_one() == 4


def test_the_report_is_byte_identical_and_holds_no_verdict_or_text(
    project: Project, tmp_path: Path
) -> None:
    _, run, _ = reviewed(project, tmp_path)
    first = paper_report_text(project, run)
    assert paper_report_text(project, run) == first
    assert paper_report_text(project, run) == first
    keys = set(json.loads(first))
    assert not keys & {"score", "recommendation", "verdict", "accept", "reject"}
    assert "We study" not in first


def test_coverage_reports_gaps_and_open_passes(project: Project, tmp_path: Path) -> None:
    _, run = opened(project, tmp_path)
    record_segmentation(
        project, run, [SegmentProposal(10, 50, Tier.DEEP, "Mid")], actor=segmenter()
    )
    c = paper_report(project, run).coverage
    assert (c.segments, c.body_chars, c.covered) == (1, len(BODY), 40)
    assert c.gaps == [(0, 10), (50, len(BODY))]
    assert (c.passes_done, c.passes_open) == (0, 2)


def test_grounding_counts_equal_the_manuscript_tables(project: Project, tmp_path: Path) -> None:
    msc, run, _ = reviewed(project, tmp_path)
    report = paper_report(project, run)
    assert report.grounding.verdicts == manuscript_report(project, msc).verdicts
    with project.index.connect() as conn:
        n = conn.execute(
            text(
                "SELECT COUNT(*) FROM manuscript_citations "
                "WHERE manuscript_id = :m AND state = 'unresolved'"
            ),
            {"m": msc},
        ).scalar_one()
    assert report.grounding.unresolved_citations == n


def test_a_merge_may_regrade_its_target(project: Project, tmp_path: Path) -> None:
    _, run, ids = reviewed(project, tmp_path)
    _minor, major_a, major_b, critical = ids
    paperreview_synthesis_record(
        project,
        run,
        [
            SynthesisEntry(finding_id=major_a, action=SynthesisAction.KEEP, rationale="Stands."),
            SynthesisEntry(
                finding_id=major_b,
                action=SynthesisAction.MERGE,
                into=major_a,
                severity=Severity.CRITICAL,
                rationale="Same, and graver.",
            ),
            SynthesisEntry(finding_id=critical, action=SynthesisAction.KEEP, rationale="Stands."),
        ],
        actor=synthesiser(),
    )
    target = next(f for f in paper_report(project, run).findings if f.finding_id == major_a)
    assert target.severity is Severity.CRITICAL and target.merged == [major_b]


def test_a_blocked_run_reports_flags_and_coverage_only(project: Project, tmp_path: Path) -> None:
    from factory.model.paper_reviews import ReviewMode
    from factory.services.paper_reviews import open_run
    from tests.paper_review_helpers import manuscript
    from tests.test_paper_reviews_ingest import INJECTED

    run = open_run(
        project,
        manuscript(project, tmp_path, INJECTED),
        mode=ReviewMode.REFEREE,
        confidential=True,
        horizon="2026-12-01",
        actor=project.human_actor(),
    )
    report = paper_report(project, run)
    assert report.ingest.flags and not report.ingest.confirmed
    assert report.findings == [] and report.derived_findings == []
    assert report.coverage.derived_references == 0 and report.grounding.terms == []
