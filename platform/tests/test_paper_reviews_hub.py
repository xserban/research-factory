"""The listing of runs for the hub and the cross-project feed: counts only for a confidential run
(slice R, plan task 7, R-143)."""

from __future__ import annotations

import json
from pathlib import Path

from factory.model.paper_reviews import FindingKind, Severity, Tier
from factory.services.context import Project
from factory.services.paper_findings import FindingProposal, paperreview_next, paperreview_record
from factory.services.paper_hub import hub_runs
from factory.services.paper_reviews import SegmentProposal, record_segmentation
from tests.paper_review_helpers import BODY, opened, reviewer, segmenter

SECRET = "The secret rationale."


def run_with_findings(project: Project, tmp_path: Path, *, confidential: bool) -> str:
    _, run = opened(project, tmp_path, confidential=confidential)
    record_segmentation(
        project,
        run,
        [SegmentProposal(0, len(BODY), Tier.LIGHT, "Whole")],
        actor=segmenter(),
    )
    actor = reviewer()
    task = paperreview_next(project, run, actor=actor)
    assert task is not None
    paperreview_record(
        project,
        task.task_id,
        [
            FindingProposal(FindingKind.CLARITY, Severity.MINOR, 0, 10, SECRET, "Fix it."),
            FindingProposal(FindingKind.STATISTICS, Severity.MAJOR, 20, 30, SECRET, None),
        ],
        actor=actor,
    )
    return run


def test_a_confidential_run_lists_counts_only(project: Project, tmp_path: Path) -> None:
    run = run_with_findings(project, tmp_path, confidential=True)
    [listed] = hub_runs(project)
    assert listed.run_id == run
    assert listed.confidential
    assert (listed.segments, listed.findings) == (1, 2)
    assert listed.by_severity == {"major": 1, "minor": 1}
    assert listed.detail is None
    dumped = listed.model_dump_json()
    assert SECRET not in dumped and "Fix it." not in dumped
    assert set(json.loads(dumped)) >= {"run_id", "findings", "segments", "by_severity"}


def test_an_open_run_lists_its_findings(project: Project, tmp_path: Path) -> None:
    run_with_findings(project, tmp_path, confidential=False)
    [listed] = hub_runs(project)
    assert not listed.confidential
    assert listed.detail is not None
    assert [(d.severity, d.kind) for d in listed.detail] == [
        (Severity.MAJOR, FindingKind.STATISTICS),
        (Severity.MINOR, FindingKind.CLARITY),
    ]


def test_a_run_not_segmented_lists_zero_counts(project: Project, tmp_path: Path) -> None:
    opened(project, tmp_path, confidential=True)
    [listed] = hub_runs(project)
    assert (listed.segments, listed.findings, listed.by_severity) == (0, 0, {})
    assert listed.detail is None


def test_no_run_lists_nothing(project: Project) -> None:
    assert hub_runs(project) == []
