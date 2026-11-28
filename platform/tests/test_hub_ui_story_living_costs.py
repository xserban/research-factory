"""The Living review and Costs & runs "The story" tabs (chapter kit) in headless Chromium.

A built hub (the `mined_world` fixture) has its living, costs and shell payloads rewritten with known numbers;
the story tab must be the default, show numbered chapters whose figures equal those payloads (computed, never
typed), leave a chapter out when the payload lacks its data (a fresh project has no cycle and says so), show
everything at once under reduced motion, keep the earlier tabs and hash links working and raise no script
error. Skipped without chromium.
"""

# ruff: noqa: E501, F811  (fixtures)

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from factory.services import hub_build as hb
from factory.services.context import Project
from tests.test_hub_build import mined_world, world  # noqa: F401  (fixtures)
from tests.test_hub_payloads_flow import listed_miners  # noqa: F401  (fixture)
from tests.test_hub_ui_chapters_pages import _chapters, _dom, _payload, _rewrite, _text
from tests.test_hub_ui_clicks import _drive

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(shutil.which("chromium") is None, reason="chromium is not on PATH"),
]


def pct(n: float, of: float) -> str:
    p = int(100 * n / of + 0.5)
    return "<1%" if p == 0 and n > 0 else f"{p}%"


@pytest.fixture
def built(mined_world: Project, tmp_path: Path) -> Path:
    ui = tmp_path / "ui"
    report = hb.build_static(mined_world, ui)
    assert not report.errors, report.errors
    return ui


# ------------------------------------------------------------------ costs


def _group(
    stage: str,
    model: str,
    miner: str | None,
    runs: int,
    units: int,
    cost: float | None,
    tin: int,
    tout: int,
) -> dict[str, Any]:
    return {
        "stage": stage,
        "model": model,
        "miner": miner,
        "runs": runs,
        "complete_runs": runs,
        "units": units,
        "cost": cost,
        "cost_per_unit": None if cost is None else cost / units,
        "median_turns": 4,
        "median_duration_s": 12.0,
        "per_unit": {"input": tin, "output": tout, "cache_read": None, "cache_write": None},
        "input_tokens": tin * units,
        "output_tokens": tout * units,
    }


def _run(
    i: int, day: str, stage: str, model: str, miner: str | None, cost: float
) -> dict[str, Any]:
    return {
        "run_id": f"run_{i:08d}",
        "stage": stage,
        "model": model,
        "miner": miner,
        "day": day,
        "cost": cost,
        "units": 10,
        "outcome": "complete",
        "complete": True,
        "turns": 3,
    }


def flat_of(dom: str) -> str:
    return _text(dom)


def _craft_costs(ui: Path) -> dict[str, Any]:
    c: dict[str, Any] = _payload(ui, "costs")
    c["groups"] = [
        _group("mine:a", "m1", "m-a", 3, 30, 6.0, 1000, 200),
        _group("mine:b", "m2", "m-b", 2, 10, 2.0, 500, 100),
        _group("screen", "m1", None, 1, 20, 2.0, 100, 50),
    ]
    c["runs"] = [
        _run(1, "2026-11-01", "mine:a", "m1", "m-a", 1.0),
        _run(2, "2026-11-01", "mine:a", "m1", "m-a", 1.0),
        _run(3, "2026-11-01", "mine:a", "m1", "m-a", 4.0),
        _run(4, "2026-11-02", "mine:b", "m2", "m-b", 1.0),
        _run(5, "2026-11-02", "mine:b", "m2", "m-b", 1.0),
        _run(6, "2026-11-04", "screen", "m1", None, 2.0),
    ]
    c["summary"] = {**c["summary"], "runs": 6, "units": 60, "cost": 10.0}
    c["over_time"] = {
        "days": ["2026-11-01", "2026-11-02", "2026-11-04"],
        "by_stage": {},
        "by_model": {},
        "by_miner": {"m-a": [6.0, 0.0, 0.0], "m-b": [0.0, 2.0, 0.0]},
    }
    _rewrite(ui, "costs", c)
    shell = _payload(ui, "shell")
    shell["prisma"] = {"identified": 40, "included": 4, "read_in_full": 0, "screened": 40}
    _rewrite(ui, "shell", shell)
    return c


def test_costs_story_is_the_default_and_the_old_tabs_stay(built: Path, tmp_path: Path) -> None:
    _craft_costs(built)
    dom = _dom(f"file://{built}/costs.html", tmp_path)
    assert 'data-tab="story"' in dom and 'data-tab="costs"' in dom and 'data-tab="runs"' in dom
    assert _chapters(dom)
    old = _dom(f"file://{built}/costs.html#tab=costs", tmp_path)
    assert not _chapters(old) and "Stages in detail" in old
    by_view = _dom(f"file://{built}/costs.html#view=model", tmp_path)  # an old link, no tab
    assert not _chapters(by_view) and "Stages in detail" in by_view
    runs = _dom(f"file://{built}/costs.html#tab=runs", tmp_path)
    assert not _chapters(runs)


def test_costs_story_chapters_and_numbers_equal_the_payload(built: Path, tmp_path: Path) -> None:
    _craft_costs(built)
    dom = _dom(f"file://{built}/costs.html", tmp_path)
    assert _chapters(dom) == [
        "ch-runs",
        "ch-miner",
        "ch-minertime",
        "ch-model",
        "ch-pass",
        "ch-dear",
        "ch-paper",
    ]
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, 8)]
    # token totals are the payload's sums: m-a 1000 x 30 in, m-b 500 x 10 in
    assert "Input tokens in total" in flat_of(dom) and "30,000" in flat_of(dom)
    assert "2 miners reported a cost over 3 days; m-a cost the most, $6.00." in flat_of(dom)
    flat = _text(dom)
    assert "6 runs were recorded over 3 days; the busiest day, 2026-11-01, had 3." in flat
    # money exactly as the payload reports it, against the whole reported cost
    assert f"$6.00 of $10.00 · {pct(6, 10)}" in flat and f"$2.00 of $10.00 · {pct(2, 10)}" in flat
    assert f"$8.00 of $10.00 · {pct(8, 10)}" in flat  # model m1: 6 + 2
    assert "m-a cost the most: $6.00 of $10.00 reported (60%)" in flat
    # tokens per unit, averaged by units: m1 = (1000*30 + 100*20) / 50 = 640
    assert "640" in flat and "1,000" in flat
    assert "The dearest run, run_00000003, cost $4.00 of $10.00 reported (40%)." in flat
    assert "$10.00 reported over 4 included papers is $2.50 for each." in flat
    assert "Whole-pass figures: no scope applies here" in flat
    assert "scope-bar" not in dom


def test_costs_story_fresh_project_says_so(built: Path, tmp_path: Path) -> None:
    c = _payload(built, "costs")
    assert c["runs"] == [] and c["groups"] == []
    dom = _dom(f"file://{built}/costs.html", tmp_path)
    assert _chapters(dom) == []
    assert "there is no story to tell" in _text(dom) and "failed to load" not in _text(dom)


def test_costs_story_leaves_out_chapters_without_data(built: Path, tmp_path: Path) -> None:
    c = _craft_costs(built)
    for r in c["runs"]:
        r["cost"] = None
    for g in c["groups"]:
        g["cost"] = None
    c["summary"]["cost"] = None
    c["over_time"] = {"days": [], "by_stage": {}, "by_model": {}, "by_miner": {}}
    _rewrite(built, "costs", c)
    dom = _dom(f"file://{built}/costs.html", tmp_path)
    assert _chapters(dom) == ["ch-runs"]


def test_costs_story_reduced_motion_shows_everything_at_once(built: Path, tmp_path: Path) -> None:
    _craft_costs(built)
    dom = _dom(f"file://{built}/costs.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) == 7 and "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_costs_page_clicks_raise_no_script_error(built: Path) -> None:
    _craft_costs(built)
    result = _drive(built / "costs.html")
    assert result["done"] and not result["errors"], result["errors"][:5]


# ------------------------------------------------------------------ living


def _add(i: int, route: str, day: str) -> dict[str, Any]:
    return {
        "work_id": f"rf:a{i}",
        "title": f"Added paper {i}",
        "year": 2026,
        "added_at": f"{day}T10:00:00Z",
        "route": route,
        "note": None,
        "ta_outcome": None,
        "ft_state": None,
        "ft_outcome": None,
        "layer": None,
        "mined": [],
    }


def _craft_living(ui: Path) -> dict[str, Any]:
    lv: dict[str, Any] = _payload(ui, "living")
    adds = [
        _add(1, "watch", "2026-11-10"),
        _add(2, "watch", "2026-11-10"),
        _add(3, "watch", "2026-11-17"),
        _add(4, "feed", "2026-11-17"),
        _add(5, "inbox", "2026-11-18"),
        _add(6, "chase", "2026-11-18"),
    ]
    lv["updates"].update(
        baseline={
            "snapshot_id": "snap_1",
            "cutoff_event": "e1",
            "recorded_at": "2026-11-02T00:00:00Z",
            "included_count": 5,
            "trigger": "manual",
        },
        open_period={"since_snapshot": "snap_1", "new_works": 6, "included_at_title_abstract": 3},
        additions=adds,
        routes={"inbox": 1, "feed": 1, "watch": 3, "chase": 1, "search": 0, "other": 0},
        growth=[
            {
                "snapshot_id": "snap_1",
                "recorded_at": "2026-11-02T00:00:00Z",
                "included_count": 5,
                "identified": 40,
                "screened": 30,
                "included": 5,
                "identified_databases": None,
                "identified_other": None,
            },
            {
                "snapshot_id": "snap_2",
                "recorded_at": "2026-11-19T00:00:00Z",
                "included_count": 9,
                "identified": 60,
                "screened": 50,
                "included": 9,
                "identified_databases": None,
                "identified_other": None,
            },
        ],
    )
    lv["updates"]["watch"] = {
        "has_plan": True,
        "until": None,
        "snapshot_every": None,
        "open_cycle": None,
        "sources": [
            {
                "source": "arxiv",
                "mode": "window",
                "interval_days": 7,
                "overlap_days": 7,
                "full_replay_every": None,
                "last_cycle": "cyc_1",
                "last_finished_at": "2026-11-17T10:00:00Z",
                "next_due": "2026-11-24T10:00:00Z",
                "due": False,
                "last_full_replay": None,
                "windows_since_full_replay": 0,
            },
            {
                "source": "pubmed",
                "mode": "window",
                "interval_days": 14,
                "overlap_days": None,
                "full_replay_every": None,
                "last_cycle": None,
                "last_finished_at": None,
                "next_due": None,
                "due": True,
                "last_full_replay": None,
                "windows_since_full_replay": 0,
            },
        ],
    }
    lv["horizon"]["sources"] = [{"source": "arxiv", "latest_search": "2026-11-17", "days_ago": 11}]
    lv["cycles"] = [
        {
            "cycle_id": "cyc_1",
            "started_at": "2026-11-10T09:00:00Z",
            "finished_at": "2026-11-10T10:00:00Z",
            "status": "complete",
            "found": 40,
            "new": 12,
            "screened": 10,
            "included": 4,
        },
        {
            "cycle_id": "cyc_2",
            "started_at": "2026-11-17T09:00:00Z",
            "finished_at": "2026-11-17T10:00:00Z",
            "status": "complete",
            "found": 25,
            "new": 5,
            "screened": 5,
            "included": 3,
        },
    ]
    fams = lv["families"]
    first, second = fams[0], fams[1]
    lv["heartbeat"] = {
        "total": 12,
        "first_day": "2026-11-01",
        "last_day": "2026-11-02",
        "family_totals": {first: 9, second: 3},
        "days": [
            {"day": "2026-11-01", "total": 5, "families": {first: 5}, "types": {}},
            {"day": "2026-11-02", "total": 7, "families": {first: 4, second: 3}, "types": {}},
        ],
    }
    _rewrite(ui, "living", lv)
    return lv


def _no_living_data(ui: Path) -> None:
    lv = _payload(ui, "living")
    lv["updates"].update(baseline=None, open_period=None, additions=[], growth=[], routes={})
    lv["updates"]["watch"] = {
        "has_plan": False,
        "until": None,
        "snapshot_every": None,
        "open_cycle": None,
        "sources": [],
    }
    lv["horizon"]["sources"] = []
    lv["cycles"] = []
    lv["heartbeat"] = {
        "total": 0,
        "first_day": None,
        "last_day": None,
        "days": [],
        "family_totals": {},
    }
    lv["feed_river"] = {"total": 0, "days": []}
    lv["feed"].update(total_ranked=0, total_shown=0)
    lv["feed"]["reactions"] = {"total": 0, "entries": 0, "over_time": [], "by_category": []}
    _rewrite(ui, "living", lv)


def test_living_story_is_the_default_and_the_old_tabs_stay(built: Path, tmp_path: Path) -> None:
    _craft_living(built)
    dom = _dom(f"file://{built}/living.html", tmp_path)
    assert 'data-tab="story"' in dom and 'data-tab="feed"' in dom and 'data-tab="beat"' in dom
    assert _chapters(dom)
    feed = _dom(f"file://{built}/living.html#tab=feed", tmp_path)
    assert not _chapters(feed)
    beat = _dom(f"file://{built}/living.html#tab=beat", tmp_path)
    assert not _chapters(beat)
    old = _dom(f"file://{built}/living.html#day=2026-11-02", tmp_path)  # an old link, no tab
    assert not _chapters(old)


def test_living_story_chapters_and_numbers_equal_the_payload(built: Path, tmp_path: Path) -> None:
    _craft_living(built)
    dom = _dom(f"file://{built}/living.html", tmp_path)
    ids = _chapters(dom)
    assert ids == ["ch-cycles", "ch-found", "ch-screened", "ch-since", "ch-beat"]
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, 6)]
    flat = _text(dom)
    assert "1 of 2 watched sources have finished a cycle; 1 is due now." in flat
    assert "cyc_1" in flat and "never" in flat
    assert (
        "6 papers entered the corpus after the baseline; 3 of them came through the watch (50%)."
        in flat
    )
    assert f"3 of 6 · {pct(3, 6)}" in flat and f"1 of 6 · {pct(1, 6)}" in flat
    assert f"30 of 40 · {pct(30, 40)}" in flat and f"50 of 60 · {pct(50, 60)}" in flat
    assert f"5 of 30 · {pct(5, 30)}" in flat and f"9 of 50 · {pct(9, 50)}" in flat
    assert "2 snapshots; the latest holds 9 included works of 60 records identified." in flat
    assert "6 works are new since snap_1; 3 of 6 were included at title and abstract (50%)." in flat
    assert "12 events were recorded over 2 days; the busiest day, 2026-11-02, had 7." in flat
    assert "Whole-pass figures: no scope applies here" in flat


def test_living_story_fresh_project_says_so(built: Path, tmp_path: Path) -> None:
    _no_living_data(built)
    dom = _dom(f"file://{built}/living.html", tmp_path)
    assert _chapters(dom) == ["ch-cycles"]
    flat = _text(dom)
    assert "No watch plan is recorded and no cycle has run." in flat
    assert "failed to load" not in flat


def test_living_story_shows_the_feed_when_there_is_one(built: Path, tmp_path: Path) -> None:
    lv = _craft_living(built)
    lv["feed_river"] = {
        "total": 7,
        "days": [
            {"day": "2026-11-01", "count": 4, "shown": 3, "sent": 0, "reactions": {}, "top": []},
            {"day": "2026-11-02", "count": 3, "shown": 1, "sent": 0, "reactions": {}, "top": []},
        ],
    }
    lv["feed"].update(total_ranked=10, total_shown=4)
    _rewrite(built, "living", lv)
    dom = _dom(f"file://{built}/living.html", tmp_path)
    assert _chapters(dom)[-1] == "ch-feed"
    assert (
        "7 feed entries came in over 2 days; 4 of 10 of the latest ranking are shown (40%)."
        in _text(dom)
    )


def test_living_story_reduced_motion_shows_everything_at_once(built: Path, tmp_path: Path) -> None:
    _craft_living(built)
    dom = _dom(f"file://{built}/living.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) == 5 and "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_living_page_clicks_raise_no_script_error(built: Path) -> None:
    _craft_living(built)
    result = _drive(built / "living.html")
    assert result["done"] and not result["errors"], result["errors"][:5]


def test_living_story_cycle_chapter_draws_per_cycle_columns(built: Path, tmp_path: Path) -> None:
    _craft_living(built)
    dom = _dom(f"file://{built}/living.html", tmp_path)
    flat = _text(dom[dom.index('id="ch-cycles"') : dom.index('id="ch-found"')])
    assert (
        "2 cycles: 65 records found, 17 new after deduplication, 7 of 15 screened works included"
        in flat
    )
    assert 'aria-label="Records found per watch cycle"' in dom
    assert 'aria-label="New works per watch cycle, by screening outcome"' in dom
