"""`factory autopilot` (slice 10, decisions 175 and 176): show, switch, enrol projects, set caps.

It parses input, calls `services/autopilot_settings` and formats the answer. Each change is a
human act in the factory scope, recorded as the configured user. Refusals print one
`field: reason` line per issue on stderr and exit 2; nothing is written then.

`factory autopilot enabled` is the gate the scheduled scripts begin with: it prints `on` and exits
0, or prints `off` and exits 4. Nothing else is printed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Annotated

import typer

from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.services import autopilot_settings as aps

if TYPE_CHECKING:
    from factory.cli.main import CliState

autopilot_app = typer.Typer(
    name="autopilot",
    help="The autopilot's settings: on, off, active projects and caps.",
    no_args_is_help=True,
)

OFF_EXIT = 4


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
        for slug in now.projects:
            typer.echo(slug)
        return
    if set_ + add + remove != 1:
        typer.echo("projects: --set, --add and --remove exclude each other", err=True)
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
