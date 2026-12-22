"""Carry out the maintenance items a human selected, one per call (slice 10, plan task T11).

Invariants:
- An item runs only if `autopilot_items.pending_items` lists it: a human selection accepted it,
  its decision is live, and it has no start. `record_item_started` and `record_item_finished`
  re-check that under the project write lock, so a second call never restarts an item.
- A run or an open pipeline holds the project: `execute_next` then writes nothing and refuses.
- A started item always has a run, or is closed in the same call: a refused start is recorded as
  started without a run and finished `skipped` with the reason; a deterministic step is recorded
  started, then finished `complete`, `failed` or `skipped`.
- Human acts (`link` kinds, `watch-full-replay` among them since `watch_run` refuses it to a
  non-human) are never executed: each is closed once (`linked`) and the hub link is returned. All
  pending human acts are closed in the call that finds them, before the next executable item,
  so they never use up one of the daily script's calls (`ExecuteResult.linked`).
- `reconcile` closes started items whose run has ended; it replaces a hook in the runner's
  watcher. The platform calls no model: a `run` item only starts a runner stage.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Final, Literal

from factory.errors import FactoryValidationError
from factory.model.base import StrictModel
from factory.model.maintenance import action_link, runner_stage
from factory.services import autopilot_items as items
from factory.services import pipeline, runner, usage_limit
from factory.services.autopilot_items import ItemState
from factory.services.context import Project
from factory.sources.registry import SourceFactory

"""The hub page that lists the plan items the autopilot leaves to the researcher."""
_DETAIL_MAX: Final = 300

ExecuteStatus = Literal["started", "done", "linked", "skipped", "nothing", "refused"]


class ExecuteResult(StrictModel):
    status: ExecuteStatus
    """`started` (a run, `run_id`), `done` (a deterministic step ended), `linked` (a human act,
    `link`), `skipped` (closed without doing it, `reason`), `nothing` (no pending item), `refused`
    (the project is held, `reason`; nothing written)."""
    decision_id: str | None = None
    item_id: str | None = None
    action: str | None = None
    run_id: str | None = None
    link: str | None = None
    outcome: str | None = None
    reason: str | None = None
    linked: tuple[str, ...] = ()
    """Item ids of the human acts closed as `linked` in this call (any status)."""


def _clip(text: str) -> str:
    return text if len(text) <= _DETAIL_MAX else text[: _DETAIL_MAX - 1] + "\u2026"


def reconcile(project: Project) -> list[str]:
    """Record `autopilot.item_finished` (`complete`; `failed` for a failed or lost run, or for a
    complete run that stopped at the usage limit with work left) for
    each started item whose run has ended; return the closed item ids. An item whose run is open,
    or that has no run, is left alone."""
    started = items.open_started(project)
    if not started:
        return []
    runner.run_status(project)  # reconciles runs whose process is gone
    closed: list[str] = []
    for state in started:
        assert state.run_id is not None
        outcome = runner.run_outcome(project, state.run_id)
        if outcome is None:
            continue
        detail = f"run {outcome}"
        if outcome == "complete" and _limit_stopped(project, state):
            # The CLI exits 0 at the usage limit: the run is `complete` with work left.
            outcome = "failed"
            detail = "stopped at the usage limit with work left; `factory resume` continues it"
        items.record_item_finished(
            project,
            decision_id=state.decision_id,
            item_id=state.item_id,
            outcome="complete" if outcome == "complete" else "failed",
            run_id=state.run_id,
            detail=detail,
        )
        closed.append(state.item_id)
    return closed


def _limit_stopped(project: Project, state: ItemState) -> bool:
    """Whether the item's complete run stopped at the usage limit (`usage_limit.limit_stop`)."""
    assert state.run_id is not None
    stage = runner_stage(state.action)
    try:
        pending = stage is not None and sum(runner.pending_units(project, stage).values()) > 0
    except FactoryValidationError:
        pending = False
    return usage_limit.limit_stop(project, state.run_id, stage_pending=pending) is not None


def _result(state: ItemState, status: ExecuteStatus, **extra: str | None) -> ExecuteResult:
    return ExecuteResult(
        status=status,
        decision_id=state.decision_id,
        item_id=state.item_id,
        action=state.action,
        **extra,
    )


def _skip(project: Project, state: ItemState, reason: str) -> ExecuteResult:
    """Close a not-yet-started item as skipped (a start without a run, then the finish)."""
    items.record_item_started(
        project, decision_id=state.decision_id, item_id=state.item_id, run_id=None
    )
    items.record_item_finished(
        project,
        decision_id=state.decision_id,
        item_id=state.item_id,
        outcome="skipped",
        detail=_clip(reason),
    )
    return _result(state, "skipped", outcome="skipped", reason=reason)


def _references_new(
    project: Project, unit_cap: int, lookup: Callable[[], Mapping[str, SourceFactory]] | None
) -> int:
    """Extract the references of up to `unit_cap` included works with a conversion and no current
    extraction, as the system actor (as the pipeline's automatic steps do). Returns their count."""
    from factory.services.document_read import default_conversion
    from factory.services.references import (
        current_extraction,
        extract_references,
        included_works,
    )
    from factory.sources.registry import lookup_sources

    project.index.sync()
    todo = [
        w
        for w in sorted(included_works(project))
        if default_conversion(project, w) is not None and current_extraction(project, w) is None
    ][:unit_cap]
    if todo:
        sources = dict((lookup or lookup_sources)())
        extract_references(project, project.system_actor(), todo, sources=sources)
    return len(todo)


def _deterministic(
    project: Project,
    state: ItemState,
    unit_cap: int,
    lookup: Callable[[], Mapping[str, SourceFactory]] | None,
) -> ExecuteResult:
    # references-new
    try:
        n = _references_new(project, unit_cap, lookup)
    except Exception as exc:  # recorded, never raised: the daily script goes on
        items.record_item_started(
            project, decision_id=state.decision_id, item_id=state.item_id, run_id=None
        )
        reason = f"{type(exc).__name__}: {exc}"
        items.record_item_finished(
            project,
            decision_id=state.decision_id,
            item_id=state.item_id,
            outcome="failed",
            detail=_clip(reason),
        )
        return _result(state, "done", outcome="failed", reason=_clip(reason))
    items.record_item_started(
        project, decision_id=state.decision_id, item_id=state.item_id, run_id=None
    )
    outcome: Literal["complete", "skipped"] = "complete" if n else "skipped"
    detail = f"{n} work(s) extracted" if n else "no work to extract"
    items.record_item_finished(
        project,
        decision_id=state.decision_id,
        item_id=state.item_id,
        outcome=outcome,
        detail=detail,
    )
    return _result(state, "done" if n else "skipped", outcome=outcome, reason=detail)


def execute_next(
    project: Project,
    *,
    unit_cap: int,
    lookup: Callable[[], Mapping[str, SourceFactory]] | None = None,
) -> ExecuteResult:
    """Reconcile, then carry out the first pending item (decision order, then item id).

    Refused with nothing written (status `refused`) while a run or a pipeline holds the project.
    `lookup` gives the reference lookup sources (tests); the default is the registry's."""
    reconcile(project)
    if runner.has_open_run(project) or pipeline.pipeline_active(project):
        return ExecuteResult(status="refused", reason="a run or a pipeline holds the project")
    pending = [s for s in items.pending_items(project) if s.status == "pending"]
    links = [s for s in pending if s.action_class == "link"]
    for link_state in links:
        items.record_item_finished(
            project,
            decision_id=link_state.decision_id,
            item_id=link_state.item_id,
            outcome="linked",
            detail="a human act: see the hub",
        )
    linked = tuple(s.item_id for s in links)
    rest = [s for s in pending if s.action_class != "link"]
    if not rest:
        if not links:
            return ExecuteResult(status="nothing")
        link = action_link(project.paths.slug, links[0].action)
        return _result(links[0], "linked", link=link, outcome="linked").model_copy(
            update={"linked": linked}
        )
    return _execute_one(project, rest[0], unit_cap, lookup).model_copy(update={"linked": linked})


def _execute_one(
    project: Project,
    state: ItemState,
    unit_cap: int,
    lookup: Callable[[], Mapping[str, SourceFactory]] | None,
) -> ExecuteResult:
    """Carry out one executable (`run` or `deterministic`) item."""
    if state.action_class == "deterministic":
        return _deterministic(project, state, unit_cap, lookup)
    stage = runner_stage(state.action)
    assert stage is not None
    orphan = _unrecorded_run(project, state, stage)
    if orphan is not None:
        # An earlier call started this item's run and stopped before recording it: adopt that
        # run, never start a second one.
        items.record_item_started(
            project, decision_id=state.decision_id, item_id=state.item_id, run_id=orphan
        )
        return _result(state, "started", run_id=orphan, reason="adopted an unrecorded run")
    try:
        run_id = runner.start_run(project, stage, unit_cap=unit_cap)
    except FactoryValidationError as exc:
        reason = "; ".join(f"{i.field}: {i.reason}" for i in exc.issues)
        if all(i.field == "stage" for i in exc.issues):
            return _skip(project, state, reason)  # nothing to do for this stage: a true skip
        # PATH, launch, calibration, a run or pipeline opened meanwhile: transient, retried
        # by the next call, nothing written.
        return _result(state, "refused", reason=reason)
    items.record_item_started(
        project, decision_id=state.decision_id, item_id=state.item_id, run_id=run_id
    )
    return _result(state, "started", run_id=run_id)


def _unrecorded_run(project: Project, state: ItemState, stage: str) -> str | None:
    """The oldest run of `stage` started after the item's selection that no item start records,
    or None. Such a run is one an earlier call started without recording it (a crash between
    the two writes); a run the researcher started by hand in that window is adopted too, which
    is the same work."""
    since = items.selection_ts(project, state.decision_id)
    if since is None:
        return None
    after = datetime.fromisoformat(since)
    taken = items.recorded_run_ids(project)
    found = [
        v
        for v in runner.run_status(project, reconcile=False)
        if v.stage == stage
        and v.run_id not in taken
        and datetime.fromisoformat(v.started_at) > after
    ]
    return min(found, key=lambda v: datetime.fromisoformat(v.started_at)).run_id if found else None
