# ruff: noqa: F811  (pytest fixtures imported from extraction_helpers)
"""The per-work row cap of a capped tier (shakedown la-brief-8): uncapped, the brief extractor
copied whole results tables, 11 to over 184 rows a work. Past the cap a row is rejected with
`tier-cap-reached`; a correction (a row that supersedes a live one) is not a new row."""

from __future__ import annotations

import pytest

from factory.events.envelope import Actor
from factory.model.levels import Tier
from factory.model.screening import PassLabel
from factory.services import extraction
from factory.services.context import Project
from factory.services.extraction import extract_next, extract_record
from factory.services.tier_caps import EXTRACT_ROW_CAP
from factory.tiers.plans import PLANS
from tests.extraction_helpers import (  # noqa: F401
    _r,
    ext_a,
    screened,
    world,
)


def _capped(monkeypatch: pytest.MonkeyPatch, cap: int) -> None:
    monkeypatch.setattr(
        extraction, "tier_cap", lambda _p, which: cap if which == EXTRACT_ROW_CAP else None
    )


def test_the_brief_caps_rows_per_work() -> None:
    assert PLANS[Tier.BRIEF].stage("extract").caps["max_rows_per_work"] == 8


def test_rows_past_the_cap_are_rejected(
    project: Project,
    ext_a: Actor,
    world: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _capped(monkeypatch, 1)
    batch = extract_next(project, ext_a, PassLabel.A).batch
    assert batch is not None
    res = extract_record(project, ext_a, batch.task_id, [_r("1"), _r("2", "t1.r3.c3")])
    assert len(res.rows.written) == 1
    assert [e.index for e in res.rows.rejected] == [1]
    assert "tier-cap-reached" in res.rows.rejected[0].issues[0].reason
    again = extract_record(project, ext_a, batch.task_id, [_r("2", "t1.r3.c3")])
    assert again.rows.written == [] and len(again.rows.rejected) == 1


def test_a_correction_at_the_cap_is_accepted(
    project: Project,
    ext_a: Actor,
    world: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _capped(monkeypatch, 1)
    batch = extract_next(project, ext_a, PassLabel.A).batch
    assert batch is not None
    first = extract_record(project, ext_a, batch.task_id, [_r(value="1")])
    assert len(first.rows.written) == 1
    fixed = extract_record(
        project, ext_a, batch.task_id, [_r("2", "t1.r3.c3")], supersedes={0: first.rows.written[0]}
    )
    assert len(fixed.rows.written) == 1, fixed.rows.rejected


def test_an_uncapped_project_takes_every_row(
    project: Project,
    ext_a: Actor,
    world: list[str],
) -> None:
    batch = extract_next(project, ext_a, PassLabel.A).batch
    assert batch is not None
    rows = [_r("1"), _r("2", "t1.r3.c3")]
    assert len(extract_record(project, ext_a, batch.task_id, rows).rows.written) == 2
