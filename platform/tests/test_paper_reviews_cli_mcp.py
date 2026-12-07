"""The paper review tools and `factory paperreview`: thin wiring over the services (slice R)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from factory.cli.main import app
from factory.clock import FixedClock
from factory.config import Settings
from factory.model.paper_reviews import ReviewMode
from factory.services.context import Project
from factory.services.paper_reviews import open_run
from tests.cli_helpers import _env
from tests.helpers import S2, S3, install_skill, open_session
from tests.paper_review_helpers import BODY, manuscript
from tests.test_mcp_cards import _session

AS = {"role": "reviewer", "model": "claude-opus-5-5", "skill": "rf-paper-review"}
runner = CliRunner()


def _run(root: Path, *args: str) -> tuple[int, str]:
    result = runner.invoke(app, list(args), env=_env(root))
    return result.exit_code, result.stdout


def _open(project: Project, msc: str, mode: ReviewMode, horizon: str = "2026-12-01") -> str:
    """Open the run through the service on the project's fixed clock. The CLI would mint its event
    ids from the wall clock, which sorts after every id the fixed-clock MCP server mints, and the
    fold applies events in id order: a segmentation or lookup would then precede its run."""
    return open_run(
        project,
        msc,
        mode=mode,
        confidential=mode is ReviewMode.REFEREE,
        horizon=horizon,
        actor=project.human_actor(),
    )


@pytest.mark.anyio
async def test_segment_review_synthesise_and_report_flow(
    settings: Settings,
    project: Project,
    clock: FixedClock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_skill(settings, "rf-paper-review")
    msc = manuscript(project, tmp_path)
    run = _open(project, msc, ReviewMode.OWN)
    _session(monkeypatch, S2)
    async with open_session(settings, clock) as client:
        seg = await client.call(
            "paperreview_segment_record",
            project="demo",
            run_id=run,
            segments=[{"start": 0, "end": len(BODY), "tier": "light", "label": "Whole"}],
            **AS,
        )
        assert seg["ok"] is True, seg
        assert seg["data"]["covered"] == len(BODY) and seg["data"]["gaps"] == []
    _session(monkeypatch, S3)
    async with open_session(settings, clock) as client:
        nxt = await client.call("paperreview_next", project="demo", run_id=run, **AS)
        task = nxt["data"]["task"]
        assert task is not None and (task["start"], task["end"]) == (0, len(BODY))
        read = await client.call(
            "paperreview_read", project="demo", run_id=run, segment_id=task["segment_id"], **AS
        )
        assert read["ok"] is True, read
        assert read["data"]["text"] == BODY
        rec = await client.call(
            "paperreview_record",
            project="demo",
            task_id=task["task_id"],
            findings=[
                {
                    "kind": "clarity",
                    "severity": "minor",
                    "start": 0,
                    "end": 10,
                    "rationale": "Vague.",
                    "fix": None,
                }
            ],
            **AS,
        )
        assert rec["ok"] is True, rec
        finding = rec["data"]["finding_ids"][0]
        # the reviewer does not read the report of its own run
        refused = await client.call("paperreview_report", project="demo", run_id=run)
        assert refused["ok"] is False
    _session(monkeypatch, "01JZ9Q3K5M7N8P0R2S4T6V8W1C")
    async with open_session(settings, clock) as client:
        done = await client.call(
            "paperreview_synthesis_record",
            project="demo",
            run_id=run,
            actions=[{"finding_id": finding, "action": "keep", "rationale": "Stands."}],
            **AS,
        )
        assert done["ok"] is True, done
        report = await client.call("paperreview_report", project="demo", run_id=run)
        assert report["ok"] is True
        assert report["data"]["synthesized"] is True
        assert [f["status"] for f in report["data"]["findings"]] == ["kept"]


@pytest.mark.anyio
async def test_bad_arguments_are_refused_with_fields(
    settings: Settings,
    project: Project,
    clock: FixedClock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_skill(settings, "rf-paper-review")
    run = _open(project, manuscript(project, tmp_path), ReviewMode.OWN)
    _session(monkeypatch, S2)
    async with open_session(settings, clock) as client:
        bad = await client.call(
            "paperreview_segment_record",
            project="demo",
            run_id=run,
            segments=[{"start": 0, "end": 5, "tier": "huge", "label": "x"}],
            **AS,
        )
        assert bad["ok"] is False
        assert "tier" in str(bad)


def test_cli_open_status_and_report(settings: Settings, project: Project, tmp_path: Path) -> None:
    msc = manuscript(project, tmp_path)
    code, out = _run(settings.root, "paperreview", "status")
    assert code == 0 and "no runs" in out
    code, out = _run(settings.root, "paperreview", "open", msc, "--mode", "referee")
    assert code == 0, out
    run = out.split()[-1]
    code, out = _run(settings.root, "paperreview", "status")
    assert code == 0 and run in out and "confidential" in out
    code, out = _run(settings.root, "paperreview", "report", run)
    assert code == 0 and '"run_id"' in out
    assert "We study" not in out
    code, out = _run(settings.root, "paperreview", "open", msc, "--mode", "judge")
    assert code != 0


def test_cli_report_is_not_written_under_the_project(
    settings: Settings, project: Project, tmp_path: Path
) -> None:
    run = _open(project, manuscript(project, tmp_path), ReviewMode.OWN)
    inside = project.paths.dir / "report.json"
    code, _ = _run(settings.root, "paperreview", "report", run, "--out", str(inside))
    assert code != 0 and not inside.exists()


@pytest.mark.anyio
async def test_ground_tool_records_a_lookup_and_the_report_shows_it(
    settings: Settings,
    project: Project,
    clock: FixedClock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_skill(settings, "rf-paper-review")
    run = _open(project, manuscript(project, tmp_path), ReviewMode.OWN)
    _session(monkeypatch, S2)
    async with open_session(settings, clock) as client:
        done = await client.call(
            "paperreview_ground", project="demo", run_id=run, terms=["zebra quantum"], **AS
        )
        assert done["ok"] is True, done
        term = done["data"]["terms"][0]
        assert term["works"] == [] and term["statement"] == "not in this corpus"
        bad = await client.call(
            "paperreview_ground", project="demo", run_id=run, terms=[BODY[3:40]], **AS
        )
        assert bad["ok"] is False and "terms" in str(bad)
    code, out = _run(settings.root, "paperreview", "report", run)
    assert code == 0 and "not in this corpus" in out and "Absence from this corpus" in out
    assert BODY[3:23] not in out
    code, out = _run(settings.root, "paperreview", "status", run)
    assert code == 0 and "grounding: 1 term(s), 1 not in this corpus" in out


def test_cli_refuses_not_confidential_for_student_and_referee_without_force(
    settings: Settings, project: Project, tmp_path: Path
) -> None:
    msc = manuscript(project, tmp_path)
    for mode in ("student", "referee"):
        code, _ = _run(
            settings.root, "paperreview", "open", msc, "--mode", mode, "--not-confidential"
        )
        assert code != 0
    code, _ = _run(
        settings.root,
        "paperreview",
        "open",
        msc,
        "--mode",
        "student",
        "--not-confidential",
        "--force-shared",
    )
    assert code == 0
    code, _ = _run(settings.root, "paperreview", "open", msc, "--mode", "own", "--not-confidential")
    assert code == 0


def test_the_human_paperreview_commands_are_gated_and_a_reader_is_refused() -> None:
    from factory.model.members import ProjectRole
    from factory.services.access import ROLE_PERMISSIONS, TOOL_PERMISSIONS, Permission

    assert TOOL_PERMISSIONS["cli:paperreview open"] is Permission.WORK_RUN
    assert TOOL_PERMISSIONS["cli:paperreview confirm"] is Permission.HUMAN_CONFIRM
    assert TOOL_PERMISSIONS["cli:paperreview tier"] is Permission.HUMAN_CONFIRM
    held = ROLE_PERMISSIONS[ProjectRole.OBSERVER]
    for tool in ("open", "confirm", "tier"):
        assert TOOL_PERMISSIONS[f"cli:paperreview {tool}"] not in held
