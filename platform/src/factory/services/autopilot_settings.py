"""The autopilot's settings: recorded in the factory scope, read as the latest event (decisions
175, 176).

Invariants:
- A setting is an `autopilot.configured` event, a full setting each time; the latest one wins.
  With no event the defaults hold: off, no project, a $5 daily cap, 20 records per project.
- Only a human actor configures. Any other actor is refused before the scope is touched: nothing
  is written (R-F3). The fold ignores such an event anyway.
- Every project named must exist under the root and be eligible. A project is eligible unless
  it holds a paper-review run marked confidential (slice R keeps confidentiality as a per-run
  flag, `paper_review.opened.confidential`, not a project mark, so a project with one such run is
  excluded as a whole). Eligibility is read from the project's own index and never opens a
  manuscript.
- `configure` merges the given fields over the current setting and writes one event; it writes
  nothing when a field is invalid. Reading never writes.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from sqlalchemy import select

from factory.clock import Clock
from factory.config import Settings
from factory.errors import FactoryValidationError, ValidationIssue
from factory.events.envelope import Actor
from factory.model.autopilot import MAX_DAILY_CAP_USD, MAX_SCREEN_CAP, AutopilotConfigured
from factory.model.identity import SLUG_RE
from factory.services.context import list_projects, open_project
from factory.services.factory_scope import factory_scope_exists, open_factory_scope
from factory.services.paper_reviews import list_runs

_READ_SESSION = "0" * 26  # a read opens the scopes but never mints an event
_SLUG = re.compile(SLUG_RE)

DEFAULT_DAILY_CAP_USD = 5.0
DEFAULT_SCREEN_CAP = 20
DEFAULT_PROJECTS: tuple[str, ...] = ("agentic-science", "chest-ct-vlm")
"""Ruling R6: the projects the install-time setting enrols, when they exist and are eligible."""


@dataclass(frozen=True)
class AutopilotSettings:
    enabled: bool = False
    projects: tuple[str, ...] = ()
    daily_cap_usd: float = DEFAULT_DAILY_CAP_USD
    screen_cap_per_project: int = DEFAULT_SCREEN_CAP
    configured: bool = False
    """True once an `autopilot.configured` event has been folded."""
    event_id: str | None = None
    actor: str | None = None
    ts: str | None = None


def _refuse(field: str, reason: str) -> FactoryValidationError:
    return FactoryValidationError([ValidationIssue(field, reason)])


def current(settings: Settings, *, clock: Clock) -> AutopilotSettings:
    """The latest setting, or the defaults when none was ever recorded. Reads only."""
    if not factory_scope_exists(settings):
        return AutopilotSettings()
    scope = open_factory_scope(settings, session=_READ_SESSION, clock=clock)
    table = scope.tables["autopilot"]
    row = scope.read(lambda conn: conn.execute(select(table)).mappings().first())
    if row is None:
        return AutopilotSettings()
    return AutopilotSettings(
        enabled=bool(row["enabled"]),
        projects=tuple(json.loads(str(row["projects"]))),
        daily_cap_usd=float(row["daily_cap_usd"]),
        screen_cap_per_project=int(row["screen_cap_per_project"]),
        configured=True,
        event_id=str(row["event_id"]),
        actor=str(row["actor"]),
        ts=str(row["ts"]),
    )


def eligible_projects(settings: Settings, *, clock: Clock) -> list[str]:
    """Every project under the root except those holding a confidential paper-review run."""
    out: list[str] = []
    for slug in list_projects(settings):
        project = open_project(settings, slug, session=_READ_SESSION, clock=clock)
        if not any(run.confidential for run in list_runs(project)):
            out.append(slug)
    return out


def configure(
    settings: Settings,
    actor: Actor,
    *,
    clock: Clock,
    enabled: bool | None = None,
    projects: tuple[str, ...] | list[str] | None = None,
    daily_cap_usd: float | None = None,
    screen_cap_per_project: int | None = None,
) -> str:
    """Merge the given fields over the current setting and record it; return the event id."""
    if actor.kind != "human":
        raise _refuse("actor", "autopilot.configured is written by a human actor")
    now = current(settings, clock=clock)
    merged_projects = now.projects if projects is None else tuple(sorted(set(projects)))
    issues: list[ValidationIssue] = []
    eligible = set(eligible_projects(settings, clock=clock))
    for slug in merged_projects:
        if not _SLUG.match(slug):
            issues.append(ValidationIssue("projects", f"{slug!r} is not a project slug"))
        elif slug not in eligible and projects is not None:
            issues.append(ValidationIssue("projects", f"{slug!r} is not an eligible project"))
    cap = now.daily_cap_usd if daily_cap_usd is None else daily_cap_usd
    if not 0 < cap <= MAX_DAILY_CAP_USD:
        issues.append(
            ValidationIssue("daily_cap_usd", f"must be above 0 and at most {MAX_DAILY_CAP_USD:g}")
        )
    screen = now.screen_cap_per_project
    if screen_cap_per_project is not None:
        screen = screen_cap_per_project
    if not 1 <= screen <= MAX_SCREEN_CAP:
        issues.append(ValidationIssue("screen_cap_per_project", f"must be 1..{MAX_SCREEN_CAP}"))
    if issues:
        raise FactoryValidationError(issues)
    payload = AutopilotConfigured(
        enabled=now.enabled if enabled is None else enabled,
        projects=merged_projects,
        daily_cap_usd=cap,
        screen_cap_per_project=screen,
    )
    scope = open_factory_scope(settings, session=actor.session, clock=clock)
    with scope.writing():  # the event id is minted under the lock, above the log's newest
        event = scope.events.make("autopilot.configured", payload, actor)
        scope.record([event])
    return event.id


def install_defaults(settings: Settings, actor: Actor, *, clock: Clock) -> str | None:
    """Write the first setting (off; ruling R6's projects that exist and are eligible; default
    caps) unless one already exists; return its event id, or None when nothing was written."""
    if current(settings, clock=clock).configured:
        return None
    eligible = set(eligible_projects(settings, clock=clock))
    return configure(
        settings,
        actor,
        clock=clock,
        enabled=False,
        projects=tuple(p for p in DEFAULT_PROJECTS if p in eligible),
    )
