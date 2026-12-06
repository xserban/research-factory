"""Helpers for the paper review tests: a manuscript, agents of the review skill, forged events."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from factory.events.envelope import Actor
from factory.model.base import StrictModel
from factory.model.manuscripts import ManuscriptFormat
from factory.model.paper_reviews import ReviewMode
from factory.services.context import Project
from factory.services.manuscripts import add_manuscript
from factory.services.paper_reviews import open_run
from tests.helpers import S2, S3

ULID = "01JZ9Q3K5M7N8P0R2S4T6V8W"
BODY = (
    "We study protein folding with a transformer. The model is trained on public structures. "
    "Results improve on every benchmark we tried. We discuss limits of the evaluation at length."
)
SKILL = "rf-paper-review@1a2b3c4d"


def reviewer(session: str = S2, skill: str = SKILL, name: str = "reviewer") -> Actor:
    return Actor(
        kind="agent", id=name, user="obd", session=session, model="claude-opus-5-5", skill=skill
    )


def segmenter() -> Actor:
    return reviewer(S2, name="segmenter")


def synthesiser() -> Actor:
    return reviewer(S3, name="synthesiser")


def manuscript(project: Project, tmp_path: Path, body: str = BODY) -> str:
    path = tmp_path / "paper.md"
    path.write_text(body, encoding="utf-8")
    return add_manuscript(
        project,
        path,
        fmt=ManuscriptFormat.MARKDOWN,
        bib=None,
        label="Draft",
        actor=project.human_actor(),
    )


def opened(
    project: Project, tmp_path: Path, *, confidential: bool = False, body: str = BODY
) -> tuple[str, str]:
    """A manuscript and a run on it: `(manuscript_id, run_id)`."""
    msc = manuscript(project, tmp_path, body)
    run = open_run(
        project,
        msc,
        mode=ReviewMode.OWN,
        confidential=confidential,
        horizon="2026-12-01",
        actor=project.human_actor(),
    )
    return msc, run


def forge(project: Project, type_: str, model: StrictModel, actor: Actor) -> None:
    blob = None if actor.kind == "human" else project.blobs.put_json({"forged": True})
    project.record([project.events.make(type_, model, actor, input_blob=blob)])


def rows(project: Project, table: str) -> list[tuple[object, ...]]:
    project.index.sync()
    with project.index.connect() as conn:
        return sorted(tuple(r) for r in conn.execute(text(f'SELECT * FROM "{table}"')))


def state(project: Project) -> dict[str, list[tuple[object, ...]]]:
    return {
        t: rows(project, t)
        for t in ("paper_runs", "paper_segments", "paper_findings", "paper_synthesis")
    }


def pid(prefix: str, n: int) -> str:
    """A well-formed id of `prefix` (`prv`, `prs`, `prf`), numbered by `n` from 1 to 99."""
    return f"{prefix}_{ULID}{n:02d}"
