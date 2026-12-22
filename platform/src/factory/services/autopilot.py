"""The autopilot's reads: the daily digest and the status (slice 10, sections 4.6 and 6).

Invariants:
- Pure reads, except `record_digest`, which appends one `autopilot.digest_recorded` (system actor)
  to the factory scope and puts its JSON as a blob. Nothing else is written.
- Every count is computed from events (project indexes and the factory scope); nothing is typed
  by an agent. No model is called and no network is touched.
- The window of a digest is `(since, cutoff]`: `since` is the cutoff of the previous recorded
  digest (None before the first), `cutoff` is the clock's now. Event ids carry their time, so a
  time maps to the newest event at or before it and the windows of the project services (event-id
  ranges) are reused as they are.
- `top` holds the first `DIGEST_TOP` cards of the factory feed's Today that were first fetched in
  the window and carry no reaction (a like, a dislike or a save). Before the ranker is first
  trained the order is newest first.
- The heartbeat file is evidence written by `ops/autopilot/daily.sh`; it never decides anything.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Final

from sqlalchemy import select, text

from factory.clock import Clock, SystemClock, format_ts
from factory.config import Settings
from factory.events.envelope import Actor
from factory.model.autopilot import (
    DIGEST_TOP,
    AutopilotDigestRecorded,
    AutopilotStatus,
    DailyDigest,
    DigestCost,
    DigestPaper,
    DigestProject,
    ProjectActivity,
)
from factory.services import autopilot_settings
from factory.services import factory_feed as ff
from factory.services.context import Project, open_project
from factory.services.factory_feed_actions import ranker_status
from factory.services.factory_scope import factory_scope_exists, open_factory_scope
from factory.services.feed_events import feed_events
from factory.services.human_queue import human_queue
from factory.services.prisma_update import update_work_ids
from factory.services.run_costs import all_run_costs

_READ_SESSION = "0" * 26  # a read opens the scopes but never mints an event
LAST: Final = "last"
"""`since="last"`: the cutoff of the last recorded digest, as `digest_get` reads it."""
BADGE_MIN: Final = 0.5
"""A project badge counts for the digest at this score or above (the hub's default weak line), or
when the project already holds the paper."""
HEARTBEAT: Final = "heartbeat.json"
STATE_ENV: Final = "AUTOPILOT_STATE_DIR"
DAILY_TIMER: Final = Path.home() / ".config" / "systemd" / "user" / "rf-autopilot-daily.timer"
_FAILED: Final = ("failed", "lost")
_RETRIEVED: Final = ("retrieved", "restored")


def _local_day(value: datetime) -> date:
    return value.astimezone().date()


def _open(settings: Settings, slug: str, clock: Clock) -> Project:
    return open_project(settings, slug, session=_READ_SESSION, clock=clock)


def _last_recorded_cutoff(settings: Settings, clock: Clock) -> str | None:
    if not factory_scope_exists(settings):
        return None
    scope = open_factory_scope(settings, session=_READ_SESSION, clock=clock)
    table = scope.tables["digests"]
    row = scope.read(
        lambda conn: conn.execute(
            select(table.c.cutoff).order_by(table.c.event_id.desc()).limit(1)
        ).first()
    )
    return None if row is None else str(row[0])


def _event_at(project: Project, ts: str | None) -> str | None:
    """The newest event id at or before `ts` (event ids are time-ordered); "" when none; None
    when `ts` is None (the start)."""
    if ts is None:
        return None
    with project.index.connect() as conn:
        found = conn.execute(
            text("SELECT max(id) FROM events WHERE ts <= :ts"), {"ts": ts}
        ).scalar_one()
    return "" if found is None else str(found)


def _count(project: Project, sql: str, since: str | None, until: str) -> int:
    with project.index.connect() as conn:
        return int(conn.execute(text(sql), {"since": since, "until": until}).scalar_one())


def _window(column: str) -> str:
    return f"({column} > :since OR :since IS NULL) AND {column} <= :until"


def _project_row(slug: str, project: Project, since: str | None, cutoff: str) -> DigestProject:
    project.index.sync()
    since_event = _event_at(project, since)
    until_event = _event_at(project, cutoff) or ""
    new, _duplicates = update_work_ids(project, since_event, until_event)
    return DigestProject(
        slug=slug,
        new_candidates=len(new),
        screened=_count(
            project,
            f"SELECT count(DISTINCT work_id) FROM decisions WHERE {_window('event_id')}",
            since_event,
            until_event,
        ),
        includes=_count(
            project,
            "SELECT count(DISTINCT work_id) FROM decisions WHERE verdict = 'include' AND "
            + _window("event_id"),
            since_event,
            until_event,
        ),
        fulltexts=_count(
            project,
            "SELECT count(DISTINCT work_id) FROM fulltext_attempts WHERE outcome IN "
            f"{_RETRIEVED!r} AND {_window('event_id')}",
            since_event,
            until_event,
        ),
        waiting=sum(item.count for item in human_queue(project).items),
        failed_runs=_count(
            project,
            "SELECT count(*) FROM runner_runs WHERE outcome IN "
            f"{_FAILED!r} AND {_window('finished_event_id')}",
            since_event,
            until_event,
        ),
    )


def _spend(settings: Settings, day: date, clock: Clock) -> tuple[float, int]:
    """`(spent, unpriced)`: cost of the runs started on local `day` in every eligible project, and
    how many of them report none. Every eligible project counts, active or not: a run of a
    project switched off today still spent money against today's cap."""
    spent = 0.0
    unpriced = 0
    for slug in autopilot_settings.eligible_projects(settings, clock=clock):
        for run in all_run_costs(_open(settings, slug, clock)):
            started = datetime.fromisoformat(run.started_at)
            if _local_day(started) != day:
                continue
            if run.cost_usd is None:
                unpriced += 1
            else:
                spent += run.cost_usd
    return round(spent, 6), unpriced


def _first_fetched(settings: Settings, clock: Clock, slugs: tuple[str, ...]) -> dict[str, datetime]:
    """When each pool entry was first fetched, over the `feed.fetched` events of the active
    projects."""
    at: dict[str, datetime] = {}
    for slug in slugs:
        project = _open(settings, slug, clock)
        for event in feed_events(project.paths.events_dir, project.catalog):
            if event.type == "feed.fetched" and event.actor.kind != "human":
                fetch_id = str(event.payload.get("fetch_id", ""))
                if fetch_id not in at or event.ts < at[fetch_id]:
                    at[fetch_id] = event.ts
    first: dict[str, datetime] = {}
    for entry in ff.load_pool(settings, clock=clock):
        times = [at[f] for f in entry.fetch_ids if f in at]
        if times:
            first[entry.entry_id] = min(times)
    return first


def _top(
    settings: Settings,
    clock: Clock,
    since: datetime | None,
    cutoff: datetime,
    trained: bool,
    slugs: tuple[str, ...],
) -> tuple[DigestPaper, ...]:
    page = ff.today(
        settings,
        page_size=10**6,
        sort="ranked" if trained else "newest",
        hide_labelled=True,
        clock=clock,
    )
    first = _first_fetched(settings, clock, slugs)
    out: list[DigestPaper] = []
    for card in page.cards:
        when = first.get(card.entry_id)
        if card.saved or when is None or when > cutoff or (since is not None and when <= since):
            continue
        out.append(
            DigestPaper(
                title=card.title,
                url=f"https://arxiv.org/abs/{card.entry_id}",
                score=card.score,
                badges=tuple(b.slug for b in card.badges if b.held or b.score >= BADGE_MIN),
            )
        )
        if len(out) == DIGEST_TOP:
            break
    return tuple(out)


def daily_digest(
    settings: Settings,
    *,
    clock: Clock,
    day: date | None = None,
    since: str | None = LAST,
    only: str | None = None,
) -> DailyDigest:
    """The digest as of now. `since`: `last` (the previous recorded cutoff), an ISO time, or None
    (the start). `day` (local) selects the runs of the cost line; default today. Rows cover the
    active projects (stored and still eligible); `only` keeps the row of that project alone (the
    top papers and the cost stay factory-wide)."""
    now = clock.now()
    cutoff = format_ts(now)
    day = day or _local_day(now)
    since_ts = _last_recorded_cutoff(settings, clock) if since == LAST else since
    setting = autopilot_settings.current(settings, clock=clock)
    active = autopilot_settings.active_projects(setting, settings, clock=clock)
    trained = ranker_status(settings, clock=clock).version is not None
    top = _top(
        settings,
        clock,
        None if since_ts is None else datetime.fromisoformat(since_ts),
        now,
        trained,
        active,
    )
    rows = tuple(
        _project_row(slug, _open(settings, slug, clock), since_ts, cutoff)
        for slug in active
        if only is None or slug == only
    )
    spent, unpriced = _spend(settings, day, clock)
    return DailyDigest(
        day=day.isoformat(),
        cutoff=cutoff,
        since=since_ts,
        ranker_trained=trained,
        top=top,
        projects=rows,
        cost=DigestCost(spent_usd=spent, cap_usd=setting.daily_cap_usd, unpriced_runs=unpriced),
    )


def render_markdown(d: DailyDigest) -> str:
    """The digest as short plain Markdown."""
    lines = [f"# Factory digest, {d.day}", ""]
    if d.top:
        lines.append("## Top papers")
        if not d.ranker_trained:
            lines.append("(ordered by date: the ranker is not trained yet)")
        for n, paper in enumerate(d.top, start=1):
            badge = f" [{', '.join(paper.badges)}]" if paper.badges else ""
            score = "" if paper.score is None else f" (score {paper.score:.2f})"
            link = "" if paper.url is None else f" <{paper.url}>"
            lines.append(f"{n}. {paper.title}{badge}{score}{link}")
    else:
        lines.append("No new papers since the last digest.")
    lines += ["", "## Projects"]
    lines += [
        f"- {p.slug}: {p.new_candidates} new candidates, {p.screened} screened, "
        f"{p.includes} included, {p.fulltexts} full texts, {p.waiting} waiting for you, "
        f"{p.failed_runs} failed runs"
        for p in d.projects
    ] or ["- no active project"]
    c = d.cost
    lines += ["", f"Agent spend today: ${c.spent_usd:.2f} of ${c.cap_usd:.2f}"]
    if c.unpriced_runs:
        lines[-1] += f" ({c.unpriced_runs} runs report no cost)"
    return "\n".join(lines) + "\n"


def record_digest(settings: Settings, *, clock: Clock, session: str = _READ_SESSION) -> str:
    """Build the digest (since the previous record) and record it; return the event id. Each call
    records one; the next call's `since` is this cutoff."""
    digest = daily_digest(settings, clock=clock)
    scope = open_factory_scope(settings, session=session, clock=clock)
    blob = scope.blobs.put_json(digest.model_dump(mode="json"))
    rows = digest.projects
    counts = {
        "top": len(digest.top),
        "projects": len(rows),
        "new_candidates": sum(p.new_candidates for p in rows),
        "screened": sum(p.screened for p in rows),
        "includes": sum(p.includes for p in rows),
        "fulltexts": sum(p.fulltexts for p in rows),
        "waiting": sum(p.waiting for p in rows),
        "failed_runs": sum(p.failed_runs for p in rows),
        "unpriced_runs": digest.cost.unpriced_runs,
    }
    payload = AutopilotDigestRecorded(cutoff=digest.cutoff, blob=blob, counts=counts)
    actor: Actor = scope.system_actor()
    with scope.writing():
        event = scope.events.make("autopilot.digest_recorded", payload, actor)
        scope.record([event])
    return event.id


def latest_digest(settings: Settings, *, clock: Clock | None = None) -> DailyDigest | None:
    """The newest recorded digest, or None when none was recorded or its blob is unreadable.
    `clock` defaults to the system clock."""
    if not factory_scope_exists(settings):
        return None
    scope = open_factory_scope(settings, session=_READ_SESSION, clock=clock or SystemClock())
    table = scope.tables["digests"]
    row = scope.read(
        lambda conn: conn.execute(
            select(table.c.blob).order_by(table.c.event_id.desc()).limit(1)
        ).first()
    )
    if row is None:
        return None
    try:
        return DailyDigest.model_validate(scope.blobs.get_json(str(row[0])))
    except (OSError, ValueError):
        return None


def default_state_dir() -> Path | None:
    """`AUTOPILOT_STATE_DIR`, else `ops/autopilot/state` of the checkout this module is in, else
    None. The CLI, MCP and hub read the heartbeat from the same place."""
    named = os.environ.get(STATE_ENV)
    if named:
        return Path(named)
    for parent in Path(__file__).resolve().parents:
        if (parent / "ops" / "autopilot").is_dir():
            return parent / "ops" / "autopilot" / "state"
    return None


def _heartbeat(state_dir: Path | None) -> dict[str, object] | None:
    if state_dir is None:
        state_dir = default_state_dir()
    if state_dir is None:
        return None
    try:
        data = json.loads((state_dir / HEARTBEAT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _activity(project: Project) -> tuple[str | None, str | None]:
    project.index.sync()
    with project.index.connect() as conn:
        cycle = conn.execute(text("SELECT max(started_at) FROM watch_cycles")).scalar_one()
        fetch = conn.execute(
            text("SELECT max(ts) FROM events WHERE type = 'feed.fetched'")
        ).scalar_one()
    return (None if cycle is None else str(cycle), None if fetch is None else str(fetch))


def status(
    settings: Settings,
    *,
    clock: Clock,
    state_dir: Path | None = None,
    timer_path: Path | None = None,
    only: str | None = None,
) -> AutopilotStatus:
    """What the autopilot is set to and has done: settings, today's spend, the last digest, the
    heartbeat file (None when absent or unreadable) and per active project (stored and still
    eligible) the last watch cycle and feed fetch. `only` keeps that project alone in `projects`
    and `activity`."""
    setting = autopilot_settings.current(settings, clock=clock)
    slugs = tuple(
        s
        for s in autopilot_settings.active_projects(setting, settings, clock=clock)
        if only is None or s == only
    )
    spent, unpriced = _spend(settings, _local_day(clock.now()), clock)
    activity = []
    for slug in slugs:
        cycle, fetch = _activity(_open(settings, slug, clock))
        activity.append(ProjectActivity(slug=slug, last_watch_cycle=cycle, last_feed_fetch=fetch))
    return AutopilotStatus(
        enabled=setting.enabled,
        projects=slugs,
        daily_cap_usd=setting.daily_cap_usd,
        screen_cap_per_project=setting.screen_cap_per_project,
        spent_usd=spent,
        unpriced_runs=unpriced,
        last_digest_cutoff=_last_recorded_cutoff(settings, clock),
        heartbeat=_heartbeat(state_dir),
        timers_installed=(timer_path or DAILY_TIMER).exists(),
        activity=tuple(activity),
    )
