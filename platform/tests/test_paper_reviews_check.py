"""The `check` rule of paper review runs: open passes, and findings whose segment is missing."""

from __future__ import annotations

from pathlib import Path

from factory.model.paper_reviews import Tier
from factory.services.check import check
from factory.services.context import Project
from factory.services.paper_reviews import SegmentProposal, record_segmentation
from tests.paper_review_helpers import BODY, opened, segmenter


def codes(project: Project) -> list[str]:
    return [f.code for f in check(project).findings if f.code.startswith("paper-review")]


def test_a_project_without_runs_has_no_finding(project: Project) -> None:
    assert codes(project) == []


def test_a_run_with_open_passes_is_reported_without_text(project: Project, tmp_path: Path) -> None:
    _, run = opened(project, tmp_path)
    record_segmentation(
        project, run, [SegmentProposal(0, len(BODY), Tier.DEEP, "Whole")], actor=segmenter()
    )
    found = [f for f in check(project).findings if f.code == "paper-review-open-passes"]
    assert len(found) == 1
    assert run in found[0].refs
    assert "2" in found[0].message
    assert "We study" not in found[0].message


def test_a_run_with_every_pass_done_is_not_reported(project: Project, tmp_path: Path) -> None:
    from factory.model.paper_reviews import FindingKind, Severity
    from factory.services.paper_findings import (
        FindingProposal,
        paperreview_next,
        paperreview_record,
    )
    from tests.paper_review_helpers import reviewer

    _, run = opened(project, tmp_path)
    record_segmentation(
        project, run, [SegmentProposal(0, len(BODY), Tier.LIGHT, "Whole")], actor=segmenter()
    )
    actor = reviewer()
    task = paperreview_next(project, run, actor=actor)
    assert task is not None
    paperreview_record(
        project,
        task.task_id,
        [FindingProposal(FindingKind.CLARITY, Severity.MINOR, 0, 5, "A reason.", None)],
        actor=actor,
    )
    assert codes(project) == []
