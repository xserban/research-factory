"""Payloads of the project-scope maintenance item events (slice 10, decision 174).

Invariants:
- Both are written by the system actor only (service and fold). `started` names the human
  selection event that licensed the item; an item is started at most once and finished at most
  once (the service refuses, the fold ignores a repeat).
- `outcome` `linked` closes a human-act item without running anything.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import StringConstraints

from factory.model.base import StrictModel
from factory.model.decisions import ItemId
from factory.model.identity import DECISION_ID_RE
from factory.model.maintenance import ACTION_RE

MAX_DETAIL = 300

ItemOutcome = Literal["complete", "failed", "linked", "skipped"]


class AutopilotItemStarted(StrictModel):
    decision_id: Annotated[str, StringConstraints(pattern=DECISION_ID_RE)]
    item_id: ItemId
    action: Annotated[str, StringConstraints(pattern=ACTION_RE)]
    selection_event_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    run_id: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None


class AutopilotItemFinished(StrictModel):
    decision_id: Annotated[str, StringConstraints(pattern=DECISION_ID_RE)]
    item_id: ItemId
    outcome: ItemOutcome
    run_id: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None
    detail: Annotated[str, StringConstraints(max_length=MAX_DETAIL)] = ""
