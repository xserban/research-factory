"""Record and read the autopilot's maintenance items (slice 10, decision 174, plan task T8).

Invariants:
- Only the system actor writes `autopilot.item_started` and `autopilot.item_finished`. A refusal
  writes nothing and returns `ValidationIssue`s; the guards are the ones the fold of
  `index/autopilot_items.py` applies, so a hand-written event that fails one changes nothing.
- An item is started only when a human selection of its maintenance decision accepted it, and at
  most once: the check and the write happen under the project write lock, so two concurrent
  callers cannot both start it. A selection is never executed by an agent.
- Human-act kinds (`link` class: `feed-send`, `snowball-round`, `protocol-amend`, `notice-assess`)
  are never started; they are closed with outcome `linked`. Any other item is finished only after
  its start, once.
- Reads come from the index. `execute_next` (running the item) is not here: task T11.
"""

from __future__ import annotations

from typing import Literal

from sqlalchemy import text

from factory.errors import FactoryValidationError, ValidationIssue
from factory.model.autopilot_items import (
    AutopilotItemFinished,
    AutopilotItemStarted,
    ItemOutcome,
)
from factory.model.base import StrictModel
from factory.model.decisions import DecisionLevel
from factory.model.maintenance import ActionClass, action_class
from factory.services.context import Project


class ItemState(StrictModel):
    decision_id: str
    item_id: str
    action: str
    action_class: ActionClass
    selected: bool
    superseded: bool
    status: Literal["pending", "started", "finished"]
    selection_event_id: str | None
    started_event: str | None
    run_id: str | None
    outcome: str | None
    detail: str | None


def _refuse(field: str, reason: str) -> FactoryValidationError:
    return FactoryValidationError([ValidationIssue(field, reason)])


def _read(project: Project, decision_id: str, item_id: str) -> ItemState:
    """Raises (`decision_id` / `item_id`: `unknown`; `decision_id`: not maintenance)."""
    with project.index.connect() as conn:
        d = conn.execute(
            text(
                "SELECT level, superseded_by, sel_event FROM decision_sets WHERE decision_id = :d"
            ),
            {"d": decision_id},
        ).first()
        if d is None:
            raise _refuse("decision_id", "unknown")
        if str(d[0]) != DecisionLevel.MAINTENANCE.value:
            raise _refuse("decision_id", "not a maintenance decision")
        i = conn.execute(
            text(
                "SELECT action, status FROM decision_items "
                "WHERE decision_id = :d AND item_id = :i AND origin = 'suggested'"
            ),
            {"d": decision_id, "i": item_id},
        ).first()
        if i is None or i[0] is None:
            raise _refuse("item_id", "unknown")
        a = conn.execute(
            text(
                "SELECT started_event, run_id, finished_event, outcome, detail "
                "FROM autopilot_items WHERE decision_id = :d AND item_id = :i"
            ),
            {"d": decision_id, "i": item_id},
        ).first()
    action = str(i[0])
    finished = a is not None and a[2] is not None
    return ItemState(
        decision_id=decision_id,
        item_id=item_id,
        action=action,
        action_class=action_class(action),
        selected=str(i[1]) == "validated",
        superseded=d[1] is not None,
        status="finished" if finished else ("started" if a is not None else "pending"),
        selection_event_id=None if d[2] is None else str(d[2]),
        started_event=None if a is None or a[0] is None else str(a[0]),
        run_id=None if a is None or a[1] is None else str(a[1]),
        outcome=None if a is None or a[3] is None else str(a[3]),
        detail=None if a is None or a[4] is None else str(a[4]),
    )


def item_state(project: Project, decision_id: str, item_id: str) -> ItemState:
    """The state of one item. Refused (`decision_id`, `item_id`) when unknown or not maintenance."""
    project.index.sync()
    return _read(project, decision_id, item_id)


def pending_items(project: Project) -> list[ItemState]:
    """Items accepted by a human selection of a live (not superseded) maintenance decision that
    have no finish yet, in decision then item order. A started, unfinished item is included."""
    project.index.sync()
    with project.index.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT i.decision_id, i.item_id FROM decision_items i "
                "JOIN decision_sets d ON d.decision_id = i.decision_id "
                "LEFT JOIN autopilot_items a ON a.decision_id = i.decision_id "
                " AND a.item_id = i.item_id "
                "WHERE d.level = 'maintenance' AND d.superseded_by IS NULL "
                " AND i.origin = 'suggested' AND i.status = 'validated' "
                " AND (a.finished_event IS NULL) "
                "ORDER BY i.decision_id, i.item_id"
            )
        ).all()
        keys = [(str(r[0]), str(r[1])) for r in rows]
    return [_read(project, d, i) for d, i in keys]


def open_started(project: Project) -> list[ItemState]:
    """Items started with a run and not finished, whatever their decision's state now (a
    superseded or re-selected decision included), in decision then item order."""
    project.index.sync()
    with project.index.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT decision_id, item_id FROM autopilot_items "
                "WHERE started_event IS NOT NULL AND finished_event IS NULL "
                " AND run_id IS NOT NULL ORDER BY decision_id, item_id"
            )
        ).all()
    return [_read(project, str(r[0]), str(r[1])) for r in rows]


def recorded_run_ids(project: Project) -> frozenset[str]:
    """Every run id an item start has recorded."""
    project.index.sync()
    with project.index.connect() as conn:
        rows = conn.execute(
            text("SELECT run_id FROM autopilot_items WHERE run_id IS NOT NULL")
        ).all()
    return frozenset(str(r[0]) for r in rows)


def selection_ts(project: Project, decision_id: str) -> str | None:
    """When the human selection of `decision_id` was recorded (index timestamp format)."""
    with project.index.connect() as conn:
        row = conn.execute(
            text("SELECT sel_ts FROM decision_sets WHERE decision_id = :d"), {"d": decision_id}
        ).first()
    return None if row is None or row[0] is None else str(row[0])


def record_item_started(
    project: Project, *, decision_id: str, item_id: str, run_id: str | None
) -> str:
    """Record that the system started a selected item and return the event id. Refused, with
    nothing written: an unknown decision or item; a decision that is not maintenance or is
    superseded; an item no human selection accepted; a human-act kind (never started); an item
    already started."""
    with project.writing():
        state = _read(project, decision_id, item_id)
        if state.superseded:
            raise _refuse("decision_id", "superseded")
        if not state.selected or state.selection_event_id is None:
            raise _refuse("item_id", "not selected by a human selection")
        if state.action_class == "link":
            raise _refuse("item_id", f"{state.action} is a human act: it is never started")
        if state.status != "pending":
            raise _refuse("item_id", f"already {state.status}")
        payload = AutopilotItemStarted(
            decision_id=decision_id,
            item_id=item_id,
            action=state.action,
            selection_event_id=state.selection_event_id,
            run_id=run_id,
        )
        event = project.events.make(
            "autopilot.item_started",
            payload,
            project.system_actor(),
            refs=[decision_id, state.selection_event_id],
        )
        project.record([event])
    return event.id


def record_item_finished(
    project: Project,
    *,
    decision_id: str,
    item_id: str,
    outcome: ItemOutcome,
    run_id: str | None = None,
    detail: str = "",
) -> str:
    """Close an item and return the event id. Refused, with nothing written: an unknown decision
    or item; an item no human selection accepted; a finish without a start, except `linked`;
    `linked` on a kind the system runs; a second finish."""
    with project.writing():
        state = _read(project, decision_id, item_id)
        # A started item was licensed when it started: it may be closed even if its decision was
        # superseded or re-selected since, so a run never leaves it started forever.
        if not state.selected and state.status != "started":
            raise _refuse("item_id", "not selected by a human selection")
        if state.status == "finished":
            raise _refuse("item_id", "already finished")
        if outcome == "linked":
            if state.action_class != "link":
                raise _refuse("outcome", f"linked is for human acts, not {state.action}")
        elif state.status != "started":
            raise _refuse("outcome", "finished without a start")
        payload = AutopilotItemFinished(
            decision_id=decision_id,
            item_id=item_id,
            outcome=outcome,
            run_id=run_id,
            detail=detail,
        )
        event = project.events.make(
            "autopilot.item_finished",
            payload,
            project.system_actor(),
            refs=[decision_id] + ([state.started_event] if state.started_event else []),
        )
        project.record([event])
    return event.id
