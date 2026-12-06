"""The `check` conditions of paper review runs (slice R).

Declares: `paper_review_hits`.

Invariants:
- Read-only, from the projection; a message holds counts and ids, never a manuscript's text or a
  finding's prose.
- `paper-review-open-passes`: a segmented run with reviewer passes still open.
- `paper-review-finding-orphan`: a finding whose segment is not one of its run's. The fold refuses
  such a finding, so a hit means the projection was changed by hand.
"""

from __future__ import annotations

from sqlalchemy import text

from factory.modules.contract import CheckHit
from factory.services.context import Project
from factory.services.paper_report import passes_of
from factory.services.paper_reviews import list_runs


def paper_review_hits(project: Project) -> list[CheckHit]:
    project.index.sync()
    hits: list[CheckHit] = []
    for run in list_runs(project):
        if not run.segmented:
            continue
        _, open_ = passes_of(project, run.run_id)
        if open_:
            hits.append(
                CheckHit(
                    "paper-review-open-passes",
                    (run.run_id,),
                    f"{open_} reviewer pass(es) of a paper review run are open",
                )
            )
    with project.index.connect() as conn:
        orphans = conn.execute(
            text(
                "SELECT f.finding_id FROM paper_findings f LEFT JOIN paper_segments s "
                "ON s.segment_id = f.segment_id AND s.run_id = f.run_id "
                "WHERE s.segment_id IS NULL ORDER BY f.finding_id"
            )
        ).all()
    if orphans:
        hits.append(
            CheckHit(
                "paper-review-finding-orphan",
                tuple(str(r[0]) for r in orphans),
                f"{len(orphans)} finding(s) name a segment their run does not have",
            )
        )
    return hits
