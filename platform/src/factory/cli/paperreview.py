"""`factory paperreview` (slice R): open, confirm, tier, status, report.

All as the researcher: these commands parse input, call a service and format its answer. `open`
starts a review run of a stored manuscript; `status` lists the runs or states one run's coverage;
`confirm` lets agents read a run whose manuscript was flagged at ingest (R-144); `tier` overrides a
segment's tier before any pass is claimed; `report` prints the derived report to stdout or a path
you name, never under the project. The
shared helpers of `factory.cli.main` are imported inside each command, because that module imports
this one to register the command group.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from factory.errors import FactoryValidationError, ValidationIssue
from factory.model.paper_reviews import ReviewMode, Tier
from factory.services import paper_hub as hub_service
from factory.services import paper_report as report_service
from factory.services import paper_reviews as reviews_service
from factory.services.manuscript_report import refuse_project_path

paperreview_app = typer.Typer(
    name="paperreview",
    help="Paper review runs over a stored manuscript: open, status, report.",
    no_args_is_help=True,
)


@paperreview_app.command("open")
def paperreview_open_cmd(
    ctx: typer.Context,
    manuscript: Annotated[str, typer.Argument(help="A manuscript id, msc_.")],
    mode: Annotated[str, typer.Option("--mode", help="own, student or referee.")],
    horizon: Annotated[
        str | None,
        typer.Option("--horizon", help="The corpus horizon, YYYY-MM-DD; today when left out."),
    ] = None,
    confidential: Annotated[
        bool | None,
        typer.Option(
            "--confidential/--not-confidential",
            help="Default: confidential for student and referee runs, not for own.",
        ),
    ] = None,
    force_shared: Annotated[
        bool,
        typer.Option(
            "--force-shared",
            help="Allow --not-confidential for a student or referee run (refused otherwise).",
        ),
    ] = False,
) -> None:
    """Open a review run of a manuscript. Agents then segment, review and synthesise it."""
    from factory.cli.main import _reporting_errors, _resolve_project, _state

    state = _state(ctx)
    with _reporting_errors():
        try:
            chosen = ReviewMode(mode)
        except ValueError:
            raise FactoryValidationError(
                [ValidationIssue("mode", "must be own, student or referee")]
            ) from None
        if chosen is not ReviewMode.OWN and confidential is False and not force_shared:
            raise FactoryValidationError(
                [
                    ValidationIssue(
                        "confidential",
                        "a student or referee run is confidential; --not-confidential needs "
                        "--force-shared",
                    )
                ]
            )
        project = _resolve_project(state)
        run_id = reviews_service.open_run(
            project,
            manuscript,
            mode=chosen,
            confidential=(chosen is not ReviewMode.OWN) if confidential is None else confidential,
            horizon=horizon or project.clock.now().date().isoformat(),
            actor=project.human_actor(),
        )
        flags = reviews_service.require_run(project, run_id).flags
    typer.echo(f"opened {run_id}")
    if flags:
        kinds = ", ".join(f"{f.kind.value} x{f.count}" for f in flags)
        typer.echo(
            f"FLAGGED ({kinds}): agents are refused until you confirm with "
            f"`factory paperreview confirm {run_id}`"
        )


@paperreview_app.command("confirm")
def paperreview_confirm_cmd(
    ctx: typer.Context,
    run: Annotated[str, typer.Argument(help="A run id, prv_.")],
) -> None:
    """Confirm a run whose manuscript was flagged (hidden or instruction-like text), so agent
    sessions may read it. Look at the flags in `report` first."""
    from factory.cli.main import _reporting_errors, _resolve_project, _state

    state = _state(ctx)
    with _reporting_errors():
        project = _resolve_project(state)
        reviews_service.confirm_run(project, run, actor=project.human_actor())
    typer.echo(f"confirmed {run}")


@paperreview_app.command("tier")
def paperreview_tier_cmd(
    ctx: typer.Context,
    run: Annotated[str, typer.Argument(help="A run id, prv_.")],
    segment: Annotated[str, typer.Argument(help="A segment id, prs_.")],
    tier: Annotated[str, typer.Argument(help="light, standard or deep.")],
) -> None:
    """Override a segment's tier before any pass of it is claimed; deep adds a second pass task."""
    from factory.cli.main import _reporting_errors, _resolve_project, _state

    state = _state(ctx)
    with _reporting_errors():
        try:
            chosen = Tier(tier)
        except ValueError:
            raise FactoryValidationError(
                [ValidationIssue("tier", "must be light, standard or deep")]
            ) from None
        project = _resolve_project(state)
        added = reviews_service.set_tier(project, run, segment, chosen, actor=project.human_actor())
    typer.echo(f"{segment}: tier {chosen.value}; {len(added)} pass task(s) added")


@paperreview_app.command("status")
def paperreview_status_cmd(
    ctx: typer.Context,
    run: Annotated[str | None, typer.Argument(help="A run id, prv_; all when left out.")] = None,
) -> None:
    """The runs of the project with their counts, or the coverage of one run."""
    from factory.cli.main import _reporting_errors, _resolve_project, _state

    state = _state(ctx)
    with _reporting_errors():
        project = _resolve_project(state)
        lines: list[str] = []
        if run is not None:
            built = report_service.paper_report(project, run)
            c = built.coverage
            lines = [
                f"{built.run_id}  {built.mode.value}  horizon {built.horizon}",
                f"segments: {c.segments}; covered {c.covered} of {c.body_chars} characters; "
                f"gaps {len(c.gaps)}",
                f"passes: {c.passes_done} done, {c.passes_open} open",
                f"grounding: {len(built.grounding.terms)} term(s), "
                f"{sum(1 for t in built.grounding.terms if t.statement)} not in this corpus",
                f"findings: {c.findings} (kept {c.kept}, merged {c.merged}, dropped {c.dropped}, "
                f"pending {c.pending}); synthesized: {'yes' if built.synthesized else 'no'}",
            ]
        else:
            for r in hub_service.hub_runs(project):
                counts = ", ".join(f"{k} {v}" for k, v in r.by_severity.items()) or "none"
                tag = "confidential" if r.confidential else "open"
                lines.append(
                    f"{r.run_id}  {r.mode.value}  {tag}  {r.manuscript_id}  "
                    f"{r.segments} segment(s), {r.findings} finding(s): {counts}"
                )
            lines = lines or ["no runs; open one with `factory paperreview open`"]
    for line in lines:
        typer.echo(line)


@paperreview_app.command("report")
def paperreview_report_cmd(
    ctx: typer.Context,
    run: Annotated[str, typer.Argument(help="A run id, prv_.")],
    out: Annotated[
        Path | None, typer.Option("--out", help="Write here, not to stdout; not under the project.")
    ] = None,
) -> None:
    """The report of a run, as JSON: findings by severity, coverage, the grounding counts and, under
    `grounding`, the uncited corpus works found per looked-up term with the corpus horizon."""
    from factory.cli.main import _reporting_errors, _resolve_project, _state

    state = _state(ctx)
    with _reporting_errors():
        project = _resolve_project(state)
        if out is not None:
            refuse_project_path(project, out)
        body = report_service.paper_report_text(project, run)
    if out is None:
        typer.echo(body)
    else:
        out.write_text(body, encoding="utf-8")
        typer.echo(f"wrote {out}")
