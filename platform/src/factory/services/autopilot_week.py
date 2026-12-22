"""The hub's "This week" read model and its one write, the maintenance select act (slice 10,
plan task T12).

Invariants:
- `project_week` and `week_data` only read events and the index; they call no model and write
  nothing. The open plan, the last selected plan and the item states come from the decision
  tables and `autopilot_items`; the numbers are computed, never typed.
- `select_plan` is the one write. It records `decision.selected` as the human actor over the
  CLI channel (the hub is the researcher's own machine, like `factory decide select`), then, for
  each selected `feed-send` item, sends every target as that human (`feed.send`; a refused send
  is reported per entry and is not fatal) and closes the item with outcome `linked`. Other
  `link` items are not touched: the researcher does them on their own pages. Run kinds are left
  for `factory autopilot execute`; the hub never starts them.
- A refusal writes nothing and is a `FactoryValidationError`: unknown, inactive or non-maintenance
  decision, a decision already selected or superseded, unknown item ids, a non-human actor, an
  empty selection without a note.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, Final

from sqlalchemy import text

from factory.clock import Clock
from factory.config import Settings
from factory.errors import FactoryValidationError, ValidationIssue
from factory.events.envelope import Actor
from factory.model.decisions import DecisionLevel
from factory.model.maintenance import action_class
from factory.model.screening import Channel
from factory.services import autopilot, pages
from factory.services import autopilot_items as items_service
from factory.services import decisions as decisions_service
from factory.services import feed as feed_service
from factory.services.context import Project, open_project
from factory.services.human_queue import human_queue
from factory.services.run_costs import RunCost

_SESSION: Final = "0" * 26
DETAIL_LIMIT: Final = 300


def _refuse(field: str, reason: str) -> FactoryValidationError:
    return FactoryValidationError([ValidationIssue(field, reason)])


def _iso_week(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def week_days(clock: Clock) -> tuple[str, frozenset[date]]:
    """The current ISO week (local time) as `YYYY-Www` and its days up to today."""
    today = autopilot._local_day(clock.now())
    monday = today - timedelta(days=today.weekday())
    return _iso_week(today), frozenset(monday + timedelta(days=n) for n in range(7))


def _note(project: Project) -> dict[str, Any] | None:
    found = pages.list_pages(project, kinds=("weekly-update",))
    if not found:
        return None
    latest = max(found, key=lambda p: p.recorded_at)
    page = pages.read_page(project, latest.page_id)
    return {
        "page_id": latest.page_id,
        "title": latest.title,
        "week": latest.scope.removeprefix("week:"),
        "recorded_at": latest.recorded_at,
        "stale": latest.stale,
        "body": str(page["body"]),
    }


def _item_rows(project: Project, decision_id: str) -> list[dict[str, Any]]:
    with project.index.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT item_id, text, grounds, recommended, status, action, targets "
                "FROM decision_items WHERE decision_id = :d AND origin = 'suggested' "
                "ORDER BY item_id"
            ),
            {"d": decision_id},
        ).all()
    out: list[dict[str, Any]] = []
    for r in rows:
        action = None if r[5] is None else str(r[5])
        out.append(
            {
                "item_id": str(r[0]),
                "text": str(r[1]),
                "grounds": list(json.loads(str(r[2]))),
                "recommended": bool(r[3]),
                "status": str(r[4]),
                "action": action,
                "action_class": None if action is None else action_class(action),
                "targets": list(json.loads(str(r[6]))),
            }
        )
    return out


def _plans(project: Project) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """`(open, last_selected)` maintenance plans. Open: the latest not superseded and without a
    selection. Last selected: the latest with an accepted selection, superseded or not."""
    rows = decisions_service.list_decisions(project, level=DecisionLevel.MAINTENANCE)
    open_rows = [d for d in rows if d.state == "open"]
    chosen = [d for d in rows if _was_selected(project, d.decision_id)]
    open_plan = None
    if open_rows:
        d = open_rows[-1]
        view = decisions_service.view_decision(project, d.decision_id)
        open_plan = {
            "decision_id": d.decision_id,
            "subject": d.subject,
            "explanation": view.explanation,
            "suggested_at": d.suggested_at,
            "items": _item_rows(project, d.decision_id),
        }
    last = None
    if chosen:
        d = chosen[-1]
        view = decisions_service.view_decision(project, d.decision_id)
        states = []
        for row in _item_rows(project, d.decision_id):
            if row["status"] != "validated":
                continue
            s = items_service.item_state(project, d.decision_id, row["item_id"])
            states.append(
                {
                    **row,
                    "state": s.status,
                    "outcome": s.outcome,
                    "run_id": s.run_id,
                    "detail": s.detail,
                }
            )
        last = {
            "decision_id": d.decision_id,
            "explanation": view.explanation,
            "selected_at": None if view.selection is None else view.selection.ts,
            "note": None if view.selection is None else view.selection.note,
            "items": states,
        }
    return open_plan, last


def _was_selected(project: Project, decision_id: str) -> bool:
    with project.index.connect() as conn:
        row = conn.execute(
            text("SELECT sel_event FROM decision_sets WHERE decision_id = :d"), {"d": decision_id}
        ).first()
    return row is not None and row[0] is not None


def project_week(
    project: Project, runs: Sequence[RunCost], *, week: str, budget_note: str = ""
) -> dict[str, Any]:
    """One project's "This week" payload: the latest weekly note, the open and the last selected
    maintenance plans, the human-queue counts, and the week's runs and cost (`runs`, already the
    project's runs of the current week)."""
    project.index.sync()
    open_plan, last = _plans(project)
    queue = human_queue(project, agent=True)
    priced = [r.cost_usd for r in runs if r.cost_usd is not None]
    return {
        "slug": project.paths.slug,
        "week": week,
        "note": _note(project),
        "open_plan": open_plan,
        "last_plan": last,
        "queue": [
            {"gate": i.gate.value, "stage": i.stage, "count": i.count, "command": i.command}
            for i in queue.items
        ],
        "runs": {
            "count": len(runs),
            "failed": sum(1 for r in runs if r.outcome not in (None, "complete")),
            "cost_usd": round(sum(priced), 6),
            "unpriced": len(runs) - len(priced),
        },
    }


def week_data(
    settings: Settings, active: Sequence[str], titles: Mapping[str, str], *, clock: Clock
) -> list[dict[str, Any]]:
    """The "This week" payload of each active project (runs of the current local ISO week)."""
    if not active:
        return []
    week, days = week_days(clock)
    by_slug: dict[str, list[RunCost]] = {s: [] for s in active}
    for slug, run in autopilot._day_runs(settings, days, clock):
        if slug in by_slug:
            by_slug[slug].append(run)
    out: list[dict[str, Any]] = []
    for slug in active:
        project = open_project(settings, slug, session=_SESSION, clock=clock)
        out.append(
            {**project_week(project, by_slug[slug], week=week), "title": titles.get(slug, slug)}
        )
    return out


def _detail(sent: Sequence[str], refused: Sequence[tuple[str, str]]) -> str:
    parts = [f"sent {len(sent)}"] if sent else []
    if refused:
        parts.append("refused " + ", ".join(f"{e}: {r}" for e, r in refused))
    return ("; ".join(parts) or "nothing to send")[:DETAIL_LIMIT]


def select_plan(
    project: Project,
    actor: Actor,
    decision_id: str,
    selected: Sequence[str],
    note: str = "",
) -> dict[str, Any]:
    """Record the human's selection of a maintenance plan and perform the `feed-send` items.
    Returns `{selection_event, sends}` where `sends` lists, per feed-send item, the entries
    sent and the entries refused with the reason. Refused with nothing written: see the module
    docstring. Refusals of the sends themselves do not undo the selection."""
    if actor.kind != "human":
        raise _refuse("actor", "only a human selects")
    if not isinstance(selected, (list, tuple)) or not all(isinstance(s, str) for s in selected):
        raise _refuse("selected", "must be a list of item ids")
    if not selected and not note.strip():
        raise _refuse("note", "an empty selection (none of these) needs a note that says why")
    project.index.sync()
    with project.index.connect() as conn:
        row = conn.execute(
            text("SELECT level, sel_event FROM decision_sets WHERE decision_id = :d"),
            {"d": decision_id},
        ).first()
    if row is None:
        raise _refuse("decision_id", "unknown")
    if str(row[0]) != DecisionLevel.MAINTENANCE.value:
        raise _refuse("decision_id", "not a maintenance decision")
    if row[1] is not None:
        raise _refuse("decision_id", "already selected")
    rows = {r["item_id"]: r for r in _item_rows(project, decision_id)}
    unknown = [
        ValidationIssue(f"selected.{i}", "not an item of this decision")
        for i, s in enumerate(selected)
        if s not in rows
    ]
    if unknown:
        raise FactoryValidationError(unknown)
    ids = list(dict.fromkeys(selected))
    event_id = decisions_service.select(project, actor, decision_id, ids, [], note, Channel.CLI)
    sends: list[dict[str, Any]] = []
    for item_id in ids:
        item = rows[item_id]
        if item["action"] != "feed-send":
            continue
        sent: list[str] = []
        refused: list[tuple[str, str]] = []
        for entry in item["targets"]:
            try:
                feed_service.send(project, actor, entry)
                sent.append(entry)
            except FactoryValidationError as exc:
                refused.append((entry, "; ".join(i.reason for i in exc.issues)))
        items_service.record_item_finished(
            project,
            decision_id=decision_id,
            item_id=item_id,
            outcome="linked",
            detail=_detail(sent, refused),
        )
        sends.append({"item_id": item_id, "sent": sent, "refused": dict(refused)})
    return {"selection_event": event_id, "sends": sends}


def parse_select_body(
    body: Mapping[str, Any],
) -> tuple[str, str, list[str], str, list[ValidationIssue]]:
    """`(project, decision_id, selected, note, issues)` of a request body; a refusal means
    nothing is written."""
    bad = [ValidationIssue(k, "unknown field") for k in body if k not in _FIELDS]
    slug, did = body.get("project"), body.get("decision_id")
    for name, value in (("project", slug), ("decision_id", did)):
        if not isinstance(value, str) or not value.strip():
            bad.append(ValidationIssue(name, "required"))
    sel = body.get("selected")
    if not isinstance(sel, list) or not all(isinstance(s, str) for s in sel):
        bad.append(ValidationIssue("selected", "must be a list of item ids"))
        sel = []
    note = body.get("note", "")
    if not isinstance(note, str):
        bad.append(ValidationIssue("note", "must be text"))
        note = ""
    return (
        slug if isinstance(slug, str) else "",
        did if isinstance(did, str) else "",
        list(sel),
        note,
        bad,
    )


_FIELDS: Final = ("project", "decision_id", "selected", "note")
