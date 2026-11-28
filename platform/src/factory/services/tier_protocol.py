"""The tier's protocol template recorded for a project (plan 2026-11-28-review-loops).

A conducted frame session gives the criteria and the planned queries; the platform fills the rest
from the tier's `ProtocolTemplate` and records the protocol as a draft through
`protocol.record_protocol`.

Invariants:
- Refused, nothing written, for a project without a tier or a tier without a template, with no
  current question, or with queries the template does not allow (a source it does not name, or
  more per source than `queries_per_source`).
- The reviewer of record is the human who created the project (the actor of `project.created`),
  never the agent that calls the tool.
- The protocol is recorded as a draft (`ready` false): readiness stays a human's act.
"""

from __future__ import annotations

from collections.abc import Sequence

from factory.errors import FactoryValidationError, ValidationIssue
from factory.events.envelope import Actor
from factory.events.reader import read_typed
from factory.model.protocol import Criterion, PlannedQuery
from factory.services.context import Project
from factory.services.protocol import ProtocolResult, record_protocol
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
) -> ProtocolResult:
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
    try:
        spec = template.instantiate(
            question.question_id, criteria=criteria, queries=queries, reviewer=creator(project)
        )
    except ValueError as exc:
        raise _refuse("queries", str(exc)) from exc
    return record_protocol(project, actor, spec, ready=False)
