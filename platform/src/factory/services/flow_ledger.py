"""The work ledger and the flow by source: one row per identified record, and the PRISMA counts
aggregated per source group.

Invariants: read-only (nothing is written); the ledger holds every canonical work and every
absorbed duplicate once; outcomes come from the functions `prisma_flow` uses, so the counts
reconcile with it (`ledger_reconciles`). Screening counts run over canonical rows only. The
full-text state of a row follows its membership of `fulltext_queue` (canonical works only), the
list `full_text_boxes` counts, so the ledger and the boxes cannot drift apart.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, fields
from typing import Literal

from pydantic import Field

from factory.model.base import StrictModel
from factory.model.protocol import ScreeningStage
from factory.model.work import ProvenanceMethod, Work
from factory.services import call_memo
from factory.services.agreement import (
    Outcome,
    cannot_assess_open,
    exclusion_criteria,
    final_outcomes,
)
from factory.services.context import Project
from factory.services.dedup import active_merges, canonical_work_stubs
from factory.services.fulltext_screening import fulltext_queue
from factory.services.fulltext_status import fulltext_status
from factory.services.prisma import UNCONVERTED, UNSPECIFIED, full_text_boxes, prisma_flow
from factory.services.search import WorkStub, list_work_stubs

OTHER_GROUP = "other"
TOTAL = "total"
FtState = Literal["retrieved", "attempted-failed", "not-sought"]


class LedgerRow(StrictModel):
    """One identified record. `canonical_id` and `merge_rule` are set on an absorbed duplicate."""

    work_id: str
    title: str
    year: int | None
    source_group: str
    sources: list[str]
    query_ids: list[str]
    run_ids: list[str]
    canonical_id: str | None
    merge_rule: str | None
    ta_outcome: Outcome | None
    ta_criterion: str | None
    ft_state: FtState | None
    ft_reasons: list[str]
    ft_outcome: Literal["included", "excluded", "pending", "awaiting"] | None
    ft_criterion: str | None


class FlowCounts(StrictModel):
    """The PRISMA counts of one source group. `ft_*` count promoted works; `ft_retrieved` counts
    works with a live document, converted or not."""

    screened: int = 0
    ta_excluded: dict[str, int] = Field(default_factory=dict)
    ta_included: int = 0
    ta_pending: int = 0
    ft_not_sought: int = 0
    ft_attempted_failed: int = 0
    ft_retrieved: int = 0
    ft_excluded: dict[str, int] = Field(default_factory=dict)
    ft_included: int = 0
    ft_pending: int = 0
    ft_awaiting: int = 0


@dataclass
class _Acc:
    """Mutable tally behind a `FlowCounts` (the model is frozen)."""

    screened: int = 0
    ta_excluded: dict[str, int] = field(default_factory=dict)
    ta_included: int = 0
    ta_pending: int = 0
    ft_not_sought: int = 0
    ft_attempted_failed: int = 0
    ft_retrieved: int = 0
    ft_excluded: dict[str, int] = field(default_factory=dict)
    ft_included: int = 0
    ft_pending: int = 0
    ft_awaiting: int = 0

    def add(self, other: "_Acc") -> None:
        for f in fields(self):
            mine, theirs = getattr(self, f.name), getattr(other, f.name)
            if isinstance(mine, dict):
                for key, n in theirs.items():
                    mine[key] = mine.get(key, 0) + n
            else:
                setattr(self, f.name, mine + theirs)

    def freeze(self) -> FlowCounts:
        return FlowCounts(**{f.name: getattr(self, f.name) for f in fields(self)})


def source_group(database_sources: Collection[str]) -> str:
    """The group of a record from the database sources that found it: `arxiv-only`,
    `openalex-only`, `both` (arxiv and openalex), `other` when no database source found it, and
    otherwise the sorted sources joined with `+`."""
    sources = sorted(set(database_sources))
    if not sources:
        return OTHER_GROUP
    if sources == ["arxiv"]:
        return "arxiv-only"
    if sources == ["openalex"]:
        return "openalex-only"
    if sources == ["arxiv", "openalex"]:
        return "both"
    return "+".join(sources)


def _group_of(work: Work | WorkStub) -> str:
    return source_group(
        {p.source for p in work.provenance if p.method is ProvenanceMethod.DATABASE}
    )


def flow_ledger(project: Project) -> list[LedgerRow]:
    """One row per canonical work and per absorbed duplicate, sorted by work id."""
    with project.index.frozen_sync(), call_memo.entering():
        raw = {work.id: work for work in list_work_stubs(project)}
        canonical = {work.id: work for work in canonical_work_stubs(project)}
        merges = active_merges(project)
        absorbed_by = {a: (m.primary, m.rule) for m in merges for a in m.absorbed}
        ta = final_outcomes(project)
        ta_criteria = exclusion_criteria(project)

        boxes = full_text_boxes(project)
        queue = fulltext_queue(project)
        eligible = {e.work_id for e in queue.eligible}
        promoted = eligible | set(queue.not_retrieved)
        states = {entry.work_id: entry for entry in fulltext_status(project).works}
        ft = ScreeningStage.FULL_TEXT
        ft_outcomes = final_outcomes(project, stage=ft) if boxes.stage_run else {}
        ft_criteria = exclusion_criteria(project, stage=ft) if boxes.stage_run else {}
        unresolved = set(cannot_assess_open(project, stage=ft)) if boxes.stage_run else set()

        rows: list[LedgerRow] = []
        for work_id in sorted(set(canonical) | set(absorbed_by) | promoted):
            work = canonical.get(work_id) or raw.get(work_id)
            if work is None:
                raise LookupError(f"work {work_id} is merged or promoted but has no work record")
            primary, rule = absorbed_by.get(work_id, (None, None))
            outcome = ta.get(work_id)
            ft_state: FtState | None = None
            reasons: list[str] = []
            ft_outcome: Literal["included", "excluded", "pending", "awaiting"] | None = None
            if work_id in promoted:
                entry = states.get(work_id)
                if work_id in eligible:
                    ft_state = "retrieved"
                elif entry is None or entry.state == "unsought":
                    ft_state = "not-sought"
                else:
                    ft_state = "attempted-failed"
                    if entry.state == "retrieved":  # a live document with no conversion
                        reasons = [UNCONVERTED]
                    else:
                        reasons = sorted(f"{r.value}: {why}" for r, why in entry.reasons.items())
                if work_id in eligible and boxes.stage_run:
                    if work_id in unresolved:
                        ft_outcome = "awaiting"
                    else:
                        got = ft_outcomes.get(work_id, Outcome.PENDING)
                        ft_outcome = got.value
            rows.append(
                LedgerRow(
                    work_id=work_id,
                    title=work.title,
                    year=work.year,
                    source_group=_group_of(work),
                    sources=sorted({p.source for p in work.provenance}),
                    query_ids=sorted({p.query_id for p in work.provenance}),
                    run_ids=sorted({p.run_id for p in work.provenance}),
                    canonical_id=primary,
                    merge_rule=rule,
                    ta_outcome=outcome,
                    ta_criterion=(ta_criteria.get(work_id) or UNSPECIFIED)
                    if outcome is Outcome.EXCLUDED
                    else None,
                    ft_state=ft_state,
                    ft_reasons=reasons,
                    ft_outcome=ft_outcome,
                    ft_criterion=(ft_criteria.get(work_id) or UNSPECIFIED)
                    if ft_outcome == "excluded"
                    else None,
                )
            )
        return rows


def _bump(counts: dict[str, int], key: str) -> None:
    counts[key] = counts.get(key, 0) + 1


def flow_by_source(
    project: Project, rows: Sequence[LedgerRow] | None = None
) -> dict[str, FlowCounts]:
    """The PRISMA counts per source group, with a `total` key over every group. Pass `rows` (the
    result of `flow_ledger`) to avoid computing the ledger again."""
    groups: dict[str, _Acc] = {}
    for row in flow_ledger(project) if rows is None else rows:
        counts = groups.setdefault(row.source_group, _Acc())
        if row.canonical_id is None:
            counts.screened += 1
            if row.ta_outcome is Outcome.INCLUDED:
                counts.ta_included += 1
            elif row.ta_outcome is Outcome.EXCLUDED:
                _bump(counts.ta_excluded, row.ta_criterion or UNSPECIFIED)
            else:
                counts.ta_pending += 1
        if row.ft_state == "not-sought":
            counts.ft_not_sought += 1
        elif row.ft_state == "attempted-failed":
            counts.ft_attempted_failed += 1
        elif row.ft_state == "retrieved":
            counts.ft_retrieved += 1
        if row.ft_outcome == "included":
            counts.ft_included += 1
        elif row.ft_outcome == "excluded":
            _bump(counts.ft_excluded, row.ft_criterion or UNSPECIFIED)
        elif row.ft_outcome == "pending":
            counts.ft_pending += 1
        elif row.ft_outcome == "awaiting":
            counts.ft_awaiting += 1
    total = _Acc()
    for counts in groups.values():
        total.add(counts)
    result = {key: groups[key].freeze() for key in sorted(groups)}
    result[TOTAL] = total.freeze()
    return result


def ledger_reconciles(project: Project, rows: Sequence[LedgerRow] | None = None) -> list[str]:
    """Mismatches between the ledger totals and `prisma_flow`; empty when they agree. Pass `rows`
    (the result of `flow_ledger`) to avoid computing the ledger again."""
    total = flow_by_source(project, rows)[TOTAL]
    flow = prisma_flow(project)
    boxes = flow.full_text
    pairs: list[tuple[str, object, object]] = [
        ("screened", total.screened, flow.screened),
        ("title/abstract included", total.ta_included, flow.included),
        ("title/abstract pending", total.ta_pending, flow.pending),
        ("title/abstract excluded", dict(sorted(total.ta_excluded.items())), flow.excluded),
        ("full-text included", total.ft_included, boxes.included),
        ("full-text pending", total.ft_pending, boxes.pending),
        ("full-text excluded", dict(sorted(total.ft_excluded.items())), boxes.excluded),
        ("full-text not sought", total.ft_not_sought, boxes.not_sought),
        ("full-text not retrieved", total.ft_attempted_failed, boxes.not_retrieved),
        ("full-text retrieved (eligible)", total.ft_retrieved, boxes.eligible),
        ("full-text awaiting classification", total.ft_awaiting, boxes.awaiting_classification),
        (
            "promoted (not sought + sought) vs title/abstract included",
            total.ft_not_sought + total.ft_attempted_failed + total.ft_retrieved,
            total.ta_included,
        ),
    ]
    return [
        f"{name}: ledger {ours} != prisma {theirs}"
        for name, ours, theirs in pairs
        if ours != theirs
    ]
