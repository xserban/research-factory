"""Paper review engine (slice R, plans R-A to R-D).

Declaration only (slice M, decision 55); behaviour stays in the services. A manuscript is split into
segments, each segment is reviewed by independent passes whose findings carry verified spans, and a
synthesis session, which reviewed nothing of the run, merges, regrades and drops findings. The
engine outputs findings and coverage, never a score or a verdict (R-141)."""

from factory.modules.contract import (
    CheckRule,
    EventFamily,
    ModuleKind,
    ModuleSpec,
    QualityRegime,
)
from factory.services.modules.base import RuleModule
from factory.services.modules.task_kinds import default_task_kinds

SPEC = ModuleSpec(
    name="paper_reviews",
    kind=ModuleKind.PROPOSAL,
    events=EventFamily(
        types=(
            "paper_review.confirmed",
            "paper_review.finding",
            "paper_review.grounded",
            "paper_review.opened",
            "paper_review.segmented",
            "paper_review.synthesized",
            "paper_review.tier_set",
        ),
        tables=(
            "paper_findings",
            "paper_groundings",
            "paper_passholders",
            "paper_runs",
            "paper_segments",
            "paper_synthesis",
        ),
    ),
    task_kinds=default_task_kinds().kinds_of("paper_reviews"),
    regime=QualityRegime(1, "none", "unit", "none", "none", ()),
    checks=(
        CheckRule("paper-review-open-passes", ("warning", "warning", "warning")),
        CheckRule("paper-review-finding-orphan", ("warning", "warning", "warning")),
    ),
)

MODULE = RuleModule(SPEC)
