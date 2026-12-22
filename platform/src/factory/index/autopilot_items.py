"""Projection of the autopilot's maintenance items (slice 10, decision 174).

`autopilot_items` has one row per (decision, item). Folds are total and atomic: an event that
fails a guard changes nothing, on rebuild too, and never raises. Both events must come from the
system actor. A start is folded only for an item of a maintenance decision that is not superseded
and is `validated` by the accepted selection, with the action the item carries, an action that is
not a human act, and the decision's accepted selection event as `selection_event_id`; a second
start of the same item is ignored. A finish is folded once per item: after a start, or, with
outcome `linked`, for a human-act item that was never started.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import Column, MetaData, String, Table, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection

from factory.clock import format_ts
from factory.events.envelope import Event
from factory.index.decisions import DecisionTables
from factory.index.projection import Handler
from factory.model.autopilot_items import AutopilotItemFinished, AutopilotItemStarted
from factory.model.decisions import DecisionLevel
from factory.model.maintenance import action_class


@dataclass(frozen=True)
class AutopilotItemTables:
    items: Table


def autopilot_item_tables(metadata: MetaData) -> AutopilotItemTables:
    items = Table(
        "autopilot_items",
        metadata,
        Column("decision_id", String, primary_key=True),
        Column("item_id", String, primary_key=True),
        Column("action", String, nullable=False),
        Column("started_event", String),
        Column("started_ts", String),
        Column("run_id", String),
        Column("finished_event", String),
        Column("finished_ts", String),
        Column("outcome", String),
        Column("detail", String),
    )
    return AutopilotItemTables(items)


def _licensed(
    conn: Connection, d: DecisionTables, decision_id: str, item_id: str
) -> tuple[str, str] | None:
    """(action, accepted selection event) of a validated item of a live maintenance decision."""
    row = conn.execute(
        select(d.decisions.c.sel_event, d.decision_items.c.action)
        .select_from(
            d.decisions.join(
                d.decision_items, d.decision_items.c.decision_id == d.decisions.c.decision_id
            )
        )
        .where(
            d.decisions.c.decision_id == decision_id,
            d.decisions.c.level == DecisionLevel.MAINTENANCE.value,
            d.decisions.c.superseded_by.is_(None),
            d.decision_items.c.item_id == item_id,
            d.decision_items.c.origin == "suggested",
            d.decision_items.c.status == "validated",
        )
    ).first()
    if row is None or row[0] is None or row[1] is None:
        return None
    return str(row[1]), str(row[0])


def autopilot_item_handlers(t: AutopilotItemTables, d: DecisionTables) -> dict[str, Handler]:
    def started(conn: Connection, event: Event) -> None:
        if event.actor.kind != "system":
            return
        try:
            p = AutopilotItemStarted.model_validate(event.payload)
        except ValidationError:
            return
        licence = _licensed(conn, d, p.decision_id, p.item_id)
        if licence is None or licence != (p.action, p.selection_event_id):
            return
        if action_class(p.action) == "link":
            return
        known = conn.execute(
            select(t.items.c.item_id).where(
                t.items.c.decision_id == p.decision_id, t.items.c.item_id == p.item_id
            )
        ).first()
        if known is not None:
            return
        conn.execute(
            sqlite_insert(t.items).values(
                decision_id=p.decision_id,
                item_id=p.item_id,
                action=p.action,
                started_event=event.id,
                started_ts=format_ts(event.ts),
                run_id=p.run_id,
            )
        )

    def finished(conn: Connection, event: Event) -> None:
        if event.actor.kind != "system":
            return
        try:
            p = AutopilotItemFinished.model_validate(event.payload)
        except ValidationError:
            return
        row = conn.execute(
            select(t.items.c.finished_event).where(
                t.items.c.decision_id == p.decision_id, t.items.c.item_id == p.item_id
            )
        ).first()
        values = {
            "finished_event": event.id,
            "finished_ts": format_ts(event.ts),
            "outcome": p.outcome,
            "detail": p.detail,
        }
        if row is not None:
            if row[0] is not None or p.outcome == "linked":
                return
            conn.execute(
                update(t.items)
                .where(t.items.c.decision_id == p.decision_id, t.items.c.item_id == p.item_id)
                .values(**values)
            )
            return
        if p.outcome != "linked":
            return
        licence = _licensed(conn, d, p.decision_id, p.item_id)
        if licence is None or action_class(licence[0]) != "link":
            return
        conn.execute(
            sqlite_insert(t.items).values(
                decision_id=p.decision_id,
                item_id=p.item_id,
                action=licence[0],
                run_id=p.run_id,
                **values,
            )
        )

    return {"autopilot.item_started": started, "autopilot.item_finished": finished}
