"""The tier's protocol template recorded for a project (plan 2026-11-28-review-loops).

A conducted frame session gives the criteria and the planned queries; the platform fills the rest
from the tier's `ProtocolTemplate` and records the protocol as a draft through
`protocol.record_protocol`.

Invariants:
- Refused, nothing written, for a project without a tier or a tier without a template, with no
  current question, or with queries the template does not allow (a source it does not name, or
  more per source than `queries_per_source`).
- A planned query the source would refuse (`search.query_issues`: its kind, filters or text) is
  refused here, so the frame session fixes it before gather tries to run it.
- The reviewer of record is the human who created the project (the actor of `project.created`),
  never the agent that calls the tool.
- At a tier whose protocol gates do not bind the conductor (`conductor.TIER_UNBOUND_GATES`: brief
  and deep, run without a person), the protocol is recorded ready, so screening can start (R-16);
  a later call is an amendment of the ready protocol with a reason naming the review findings it
  answers and an effect per changed criterion (`protocol.amend_protocol`; `semantic` is computed,
  never typed). At other tiers it is recorded as a draft: readiness stays a human's act.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from factory.errors import FactoryValidationError, ValidationIssue
from factory.events.envelope import Actor
from factory.events.reader import read_typed
from factory.model.protocol import (
    ChangeKind,
    Criterion,
    CriterionEffect,
    PlannedQuery,
    ProtocolStatus,
)
from factory.services.context import Project
from factory.services.protocol import (
    ProtocolResult,
    amend_protocol,
    current_protocol,
    record_protocol,
)
from factory.services.protocol_rules import criterion_changes, other_changes
from factory.services.question import current_question


def _refuse(field: str, reason: str) -> FactoryValidationError:
    return FactoryValidationError([ValidationIssue(field, reason)])


def creator(project: Project) -> str:
    """The id of the human who created the project."""
    for event in read_typed(project.paths.events_dir, project.catalog, ("project.created",)):
        return event.actor.user or event.actor.id
    raise _refuse("project", "the project has no project.created event")


def record_from_template(
    project: Project,
    actor: Actor,
    criteria: Sequence[Criterion],
    queries: Sequence[PlannedQuery],
    *,
    reason: str = "",
    effects: Mapping[str, CriterionEffect] | None = None,
) -> ProtocolResult:
    from factory.services.conductor import TIER_UNBOUND_GATES
    from factory.services.project import project_levels
    from factory.tiers.plans import PLANS

    tier = project_levels(project).tier
    if tier is None:
        raise _refuse("project", "the project declares no tier")
    template = PLANS[tier].protocol_template
    if template is None:
        raise _refuse("project", f"tier {tier.value} has no protocol template")
    question = current_question(project)
    if question is None:
        raise _refuse("question", "record the question first")
    from factory.model.search import QueryPurpose, QuerySpec
    from factory.services.search import query_issues
    from factory.sources.registry import default_sources

    sources = default_sources()
    bad = [
        ValidationIssue(f"queries.{i}.{issue.field}", issue.reason)
        for i, q in enumerate(queries)
        for issue in query_issues(
            project,
            QuerySpec(source=q.source, kind=q.kind, text=q.text, filters=q.filters,
                      purpose=QueryPurpose.SEARCH),
            sources,
        )
    ]  # fmt: skip
    if bad:  # a query the source would refuse at gather is refused here, at frame
        raise FactoryValidationError(bad)
    try:
        spec = template.instantiate(
            question.question_id, criteria=criteria, queries=queries, reviewer=creator(project)
        )
    except ValueError as exc:
        raise _refuse("queries", str(exc)) from exc
    if tier.value not in TIER_UNBOUND_GATES:
        return record_protocol(project, actor, spec, ready=False)
    current = current_protocol(project)
    if current is None or current.status is not ProtocolStatus.READY:
        return record_protocol(project, actor, spec, ready=True)
    if current.spec == spec:
        return ProtocolResult(
            protocol_id=current.protocol_id, status=current.status, created=False, gaps=[]
        )
    if not reason.strip():
        raise _refuse(
            "reason",
            "the protocol is ready: a change is an amendment; name the findings it answers",
        )
    declared = dict(effects or {})
    changes = criterion_changes(current.spec, spec)
    semantic = bool(
        other_changes(current.spec, spec)
        or any(kind is not ChangeKind.CHANGED for _, kind in changes)
        or any(declared.get(cid) is not CriterionEffect.CLARIFIED for cid, _ in changes)
    )
    result = amend_protocol(
        project, actor, spec, reason=reason, semantic=semantic, effects=declared
    )
    return ProtocolResult(
        protocol_id=result.to_version, status=ProtocolStatus.READY, created=True, gaps=[]
    )
