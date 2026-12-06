"""The runs of a project as the hub and the cross-project feed list them (slice R, R-143).

Declares: `hub_runs`.

Invariants:
- Read-only, from the projection.
- A confidential run is listed by ids, mode, horizon and counts alone: no finding, no rationale, no
  fix and no findings list (`detail` is None). An open run also lists its findings, by severity
  then location.
- No score, no verdict (R-141).
"""

from __future__ import annotations

from collections import Counter

from sqlalchemy import text

from factory.model.paper_reviews import FindingKind, HubFinding, HubRun, Severity
from factory.services.context import Project
from factory.services.paper_reviews import list_runs, list_segments

_RANK = {Severity.CRITICAL: 0, Severity.MAJOR: 1, Severity.MINOR: 2}


def hub_runs(project: Project) -> list[HubRun]:
    """Every run of the project in id order. The query of a confidential run selects the severity
    only, so no text of its findings is read at all."""
    out: list[HubRun] = []
    for run in list_runs(project):
        full: list[tuple[str, str, str, int, int, str]] = []
        with project.index.connect() as conn:
            if run.confidential:
                severities = [
                    str(r[0])
                    for r in conn.execute(
                        text("SELECT severity FROM paper_findings WHERE run_id = :r"),
                        {"r": run.run_id},
                    )
                ]
            else:
                for r in conn.execute(
                    text(
                        "SELECT finding_id, kind, severity, span_start, span_end, rationale "
                        "FROM paper_findings WHERE run_id = :r"
                    ),
                    {"r": run.run_id},
                ):
                    full.append((str(r[0]), str(r[1]), str(r[2]), int(r[3]), int(r[4]), str(r[5])))
                severities = [row[2] for row in full]
        counts = Counter(severities)
        detail: list[HubFinding] | None = None
        if not run.confidential:
            detail = sorted(
                (
                    HubFinding(
                        finding_id=r[0],
                        kind=FindingKind(r[1]),
                        severity=Severity(r[2]),
                        span_start=r[3],
                        span_end=r[4],
                        rationale=r[5],
                    )
                    for r in full
                ),
                key=lambda f: (_RANK[f.severity], f.span_start, f.span_end, f.finding_id),
            )
        out.append(
            HubRun(
                run_id=run.run_id,
                manuscript_id=run.manuscript_id,
                mode=run.mode,
                confidential=run.confidential,
                horizon=run.horizon,
                segments=len(list_segments(project, run.run_id)),
                findings=len(severities),
                by_severity=dict(sorted(counts.items())),
                detail=detail,
            )
        )
    return out
