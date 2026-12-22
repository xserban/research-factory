"""`factory autopilot` (slice 10, decisions 175 and 176): show, switch, enrol projects, set caps.

It parses input, calls `services/autopilot_settings` and formats the answer. Each change is a
human act in the factory scope, recorded as the configured user. Refusals print one
`field: reason` line per issue on stderr and exit 2; nothing is written then.

`digest` and `status` are reads (`digest --record` also records the digest in the factory scope).
`digest --titles` prints the top titles one per line, from today's recorded digest when there is
one (the daily script records first) and otherwise from a fresh computation; no titles, no output.

`factory autopilot enabled` is the gate the scheduled scripts begin with: it prints `on` and exits
0, or prints `off` and exits 4. Nothing else is printed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.services import autopilot as ap
from factory.services import autopilot_settings as aps

if TYPE_CHECKING:
    from factory.cli.main import CliState

autopilot_app = typer.Typer(
    name="autopilot",
    help="The autopilot's settings: on, off, active projects and caps.",
    no_args_is_help=True,
)

OFF_EXIT = 4
NOTHING_EXIT = 5


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except FactoryValidationError as exc:
        for issue in exc.issues:
            typer.echo(f"{issue.field}: {issue.reason}", err=True)
        raise typer.Exit(2) from None


def _state(ctx: typer.Context) -> CliState:
    from factory.cli import main

    return main._state(ctx)


def _human(state: CliState) -> Actor:
    user = state.settings.user
    return Actor(kind="human", id=user, user=user, session=state.session)


def _document(now: aps.AutopilotSettings) -> dict[str, object]:
    return {
        "enabled": now.enabled,
        "projects": list(now.projects),
        "daily_cap_usd": now.daily_cap_usd,
        "screen_cap_per_project": now.screen_cap_per_project,
        "configured": now.configured,
        "event_id": now.event_id,
        "actor": now.actor,
        "ts": now.ts,
    }


@autopilot_app.command("show")
def show_cmd(ctx: typer.Context) -> None:
    """The current settings as JSON. Read-only."""
    state = _state(ctx)
    typer.echo(json.dumps(_document(aps.current(state.settings, clock=state.clock)), indent=2))


def _switch(ctx: typer.Context, enabled: bool) -> None:
    state = _state(ctx)
    with _refusals():
        event_id = aps.configure(state.settings, _human(state), clock=state.clock, enabled=enabled)
    typer.echo(f"autopilot {'on' if enabled else 'off'} ({event_id})")


@autopilot_app.command("on")
def on_cmd(ctx: typer.Context) -> None:
    """Switch the autopilot on. Human only."""
    _switch(ctx, True)


@autopilot_app.command("off")
def off_cmd(ctx: typer.Context) -> None:
    """Switch the autopilot off; runs already going finish, no new run starts. Human only."""
    _switch(ctx, False)


@autopilot_app.command("enabled")
def enabled_cmd(ctx: typer.Context) -> None:
    """Print `on` and exit 0, or print `off` and exit 4. Scripts begin with this."""
    state = _state(ctx)
    if aps.current(state.settings, clock=state.clock).enabled:
        typer.echo("on")
        return
    typer.echo("off")
    raise typer.Exit(OFF_EXIT)


@autopilot_app.command("projects")
def projects_cmd(
    ctx: typer.Context,
    slugs: Annotated[list[str] | None, typer.Argument(help="Project slugs.")] = None,
    set_: Annotated[
        bool, typer.Option("--set", help="Make exactly these projects active.")
    ] = False,
    add: Annotated[bool, typer.Option("--add", help="Also activate these projects.")] = False,
    remove: Annotated[bool, typer.Option("--remove", help="Deactivate these projects.")] = False,
) -> None:
    """Print the active projects, one per line. `--set SLUG...` makes exactly these active (none
    clears the list), `--add SLUG...` and `--remove SLUG...` change it. Human only."""
    state = _state(ctx)
    now = aps.current(state.settings, clock=state.clock)
    given = set(slugs or [])
    if not (set_ or add or remove):
        if given:
            typer.echo("projects: give --set, --add or --remove with slugs", err=True)
            raise typer.Exit(2)
        for slug in aps.active_projects(now, state.settings, clock=state.clock):
            typer.echo(slug)
        return
    if set_ + add + remove != 1:
        typer.echo("projects: --set, --add and --remove exclude each other", err=True)
        raise typer.Exit(2)
    if (add or remove) and not given:
        typer.echo("projects: give at least one slug with --add or --remove", err=True)
        raise typer.Exit(2)
    if set_:
        target = given
    elif add:
        target = set(now.projects) | given
    else:
        target = set(now.projects) - given
    with _refusals():
        aps.configure(state.settings, _human(state), clock=state.clock, projects=tuple(target))
    for slug in sorted(target):
        typer.echo(slug)


@autopilot_app.command("cap")
def cap_cmd(
    ctx: typer.Context,
    usd: Annotated[float | None, typer.Option("--usd", help="Daily agent spend cap, USD.")] = None,
    screen: Annotated[
        int | None, typer.Option("--screen", help="Records screened per project per day.")
    ] = None,
) -> None:
    """Set the daily spend cap and the per-project screening cap. Human only."""
    if usd is None and screen is None:
        typer.echo("cap: give --usd or --screen", err=True)
        raise typer.Exit(2)
    state = _state(ctx)
    with _refusals():
        event_id = aps.configure(
            state.settings,
            _human(state),
            clock=state.clock,
            daily_cap_usd=usd,
            screen_cap_per_project=screen,
        )
    typer.echo(f"caps recorded ({event_id})")


@autopilot_app.command("install-defaults")
def install_defaults_cmd(ctx: typer.Context) -> None:
    """Write the first setting (off; agentic-science and chest-ct-vlm if they exist and are
    eligible; default caps) when none exists. Otherwise do nothing."""
    state = _state(ctx)
    with _refusals():
        event_id = aps.install_defaults(state.settings, _human(state), clock=state.clock)
    if event_id is None:
        typer.echo("already configured; nothing written")
        return
    typer.echo(f"defaults installed ({event_id})")


@autopilot_app.command("digest")
def digest_cmd(
    ctx: typer.Context,
    as_json: Annotated[bool, typer.Option("--json", help="Print the JSON document.")] = False,
    record: Annotated[
        bool, typer.Option("--record", help="Record the digest, then print it.")
    ] = False,
    titles: Annotated[
        bool,
        typer.Option(
            "--titles",
            help="Print the top titles, one per line. A second --record the same day shows only "
            "the papers new since the first.",
        ),
    ] = False,
) -> None:
    """The daily digest: top five new papers, one line per active project, the day's spend."""
    state = _state(ctx)
    if titles:
        found = ap.latest_digest(state.settings, clock=state.clock)
        today = state.clock.now().astimezone().date().isoformat()
        if found is None or found.day != today:
            found = ap.daily_digest(state.settings, clock=state.clock)
        for paper in found.top:
            typer.echo(paper.title)
        return
    if record:
        ap.record_digest(state.settings, clock=state.clock, session=state.session)
        built = ap.latest_digest(state.settings, clock=state.clock)
        if built is None:  # the blob was just written: unreachable unless the disk failed
            typer.echo("digest: the recorded digest cannot be read", err=True)
            raise typer.Exit(1)
    else:
        built = ap.daily_digest(state.settings, clock=state.clock)
    if as_json:
        typer.echo(json.dumps(built.model_dump(mode="json"), indent=2))
    else:
        typer.echo(ap.render_markdown(built), nl=False)


@autopilot_app.command("weekly")
def weekly_cmd(
    ctx: typer.Context,
    week: Annotated[
        str | None, typer.Option("--week", help="ISO week YYYY-Www; default the last one ended.")
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print the JSON document.")] = False,
    out: Annotated[
        Path | None, typer.Option("--out", help="Also write the Markdown to this file.")
    ] = None,
) -> None:
    """The computed weekly summary, rolled up from the week's recorded daily digests."""
    state = _state(ctx)
    with _refusals():
        built = ap.weekly_summary(state.settings, clock=state.clock, week=week)
    markdown = ap.render_weekly_markdown(built)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markdown, encoding="utf-8")
    if as_json:
        typer.echo(json.dumps(built.model_dump(mode="json"), indent=2))
    elif out is None:
        typer.echo(markdown, nl=False)


@autopilot_app.command("budget")
def budget_cmd(
    ctx: typer.Context,
    as_json: Annotated[bool, typer.Option("--json", help="Print the JSON document.")] = False,
) -> None:
    """Today's agent spend against the daily cap. Exit 3 when nothing remains. Reads only."""
    state = _state(ctx)
    now = ap.budget(state.settings, clock=state.clock)
    if as_json:
        typer.echo(json.dumps(now.model_dump(mode="json"), indent=2))
    else:
        typer.echo(
            f"{now.day}: spent ${now.spent_usd:.2f} of ${now.cap_usd:.2f}, "
            f"remaining ${now.remaining_usd:.2f}"
            + (f" ({len(now.unpriced_runs)} runs report no cost)" if now.unpriced_runs else "")
        )
    if now.exhausted:
        raise typer.Exit(3)


@autopilot_app.command("screen-plan")
def screen_plan_cmd(ctx: typer.Context) -> None:
    """One line `SLUG CAP` per active project with screening pending; nothing when none. For
    `daily.sh`. Reads only; checks no budget."""
    state = _state(ctx)
    for target in ap.screen_plan(state.settings, clock=state.clock):
        typer.echo(f"{target.slug} {target.cap}")


@autopilot_app.command("execute")
def execute_cmd(
    ctx: typer.Context,
    wait: Annotated[
        bool, typer.Option("--wait", help="Wait for a started run to end, then reconcile.")
    ] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Print the JSON document.")] = False,
) -> None:
    """Carry out the first selected maintenance item of `--project` (an active project), once.
    Exit 0 when something happened, 5 when nothing is pending, 2 on refusal, 3 when today's
    agent spend has reached the daily cap (nothing is done)."""
    from factory.cli import main
    from factory.services import autopilot_execute as ex

    state = _state(ctx)
    now = aps.current(state.settings, clock=state.clock)
    project = main._resolve_project(state)
    slug = project.paths.slug
    if slug not in aps.active_projects(now, state.settings, clock=state.clock):
        typer.echo(f"project: {slug} is not an active autopilot project", err=True)
        raise typer.Exit(2)
    if ap.budget(state.settings, clock=state.clock).exhausted:
        typer.echo("budget: today's agent spend has reached the daily cap", err=True)
        raise typer.Exit(3)
    with _refusals():
        result = ex.execute_next(project, unit_cap=now.screen_cap_per_project)
    if wait and result.status == "started" and result.run_id is not None:
        from factory.services import runner

        runner.wait(result.run_id)
        ex.reconcile(project)
    if as_json:
        typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))
    else:
        parts: list[str] = [result.status]
        if result.item_id:
            parts.append(f"{result.item_id} {result.action}")
        for extra in (result.run_id, result.link, result.reason):
            if extra:
                parts.append(extra)
        typer.echo(" | ".join(parts))
    if result.status == "refused":
        raise typer.Exit(2)
    if result.status == "nothing":
        raise typer.Exit(NOTHING_EXIT)


@autopilot_app.command("fetch")
def fetch_cmd(
    ctx: typer.Context,
    limit: Annotated[int, typer.Option("--limit", help="At most this many works (1 to 200).")] = 20,
) -> None:
    """Fetch full text, as the system, for the promoted works of `--project` (an active project)
    with no document and no attempt yet, whatever brought them in. No model."""
    from factory.cli import main, render

    state = _state(ctx)
    now = aps.current(state.settings, clock=state.clock)
    project = main._resolve_project(state)
    if project.paths.slug not in aps.active_projects(now, state.settings, clock=state.clock):
        typer.echo(f"project: {project.paths.slug} is not an active autopilot project", err=True)
        raise typer.Exit(2)
    with _refusals():
        summary = ap.fetch_promoted(project, limit=limit)
    for line in render.fetch_lines(summary):
        typer.echo(line)


@autopilot_app.command("status")
def status_cmd(
    ctx: typer.Context,
    as_json: Annotated[bool, typer.Option("--json", help="Print the JSON document.")] = False,
) -> None:
    """Settings, today's spend, the last digest, the heartbeat file and the per-project last
    watch cycle and feed fetch. Reads only."""
    state = _state(ctx)
    now = ap.status(state.settings, clock=state.clock)
    if as_json:
        typer.echo(json.dumps(now.model_dump(mode="json"), indent=2))
        return
    beat = now.heartbeat
    typer.echo(f"autopilot {'on' if now.enabled else 'off'}")
    typer.echo(f"projects: {', '.join(now.projects) or 'none'}")
    typer.echo(
        f"spent today: ${now.spent_usd:.2f} of ${now.daily_cap_usd:.2f}"
        + (f" ({now.unpriced_runs} runs report no cost)" if now.unpriced_runs else "")
    )
    typer.echo(f"last digest: {now.last_digest_cutoff or 'never'}")
    typer.echo(f"timers installed: {'yes' if now.timers_installed else 'no'}")
    typer.echo("heartbeat: " + ("none" if beat is None else json.dumps(beat, sort_keys=True)))
    for row in now.activity:
        typer.echo(
            f"{row.slug}: last watch cycle {row.last_watch_cycle or 'never'}, "
            f"last feed fetch {row.last_feed_fetch or 'never'}"
        )
