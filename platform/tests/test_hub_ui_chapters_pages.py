"""The Pipeline and Flow story views (chapters, plots, scroll reveal) in headless Chromium.

A built hub (the `mined_world` fixture) is loaded; the story view must show numbered chapters whose
figures equal the payloads (computed, never typed), show all content at once under reduced motion,
raise no script error, and leave a chapter out when the project's payload lacks its data (neutrality).
Skipped without chromium.
"""

# ruff: noqa: E501, F811  (fixtures)

from __future__ import annotations

import contextlib
import html as htmllib
import json
import os
import re
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory.services import hub_build as hb
from factory.services.context import Project
from tests.test_hub_build import mined_world, world  # noqa: F401  (fixtures)
from tests.test_hub_payloads_flow import listed_miners  # noqa: F401  (fixture)
from tests.test_hub_ui_clicks import _drive

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(shutil.which("chromium") is None, reason="chromium is not on PATH"),
]


def _dom(url: str, tmp: Path, *flags: str) -> str:
    sink = tmp / "dom.html"
    with sink.open("wb") as fh:
        proc = subprocess.Popen(
            [
                "chromium",
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                f"--user-data-dir={tmp / 'profile'}",
                "--virtual-time-budget=5000",
                *flags,
                "--dump-dom",
                url,
            ],
            stdout=fh,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            pass
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
    return sink.read_text(encoding="utf-8", errors="replace")


def _text(dom: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", dom)))


def _payload(ui: Path, name: str) -> Any:
    return json.loads((ui / f"data/{name}.json").read_text(encoding="utf-8"))


def _rewrite(ui: Path, name: str, data: Any) -> None:
    (ui / f"data/{name}.json").write_text(json.dumps(data), encoding="utf-8")
    (ui / f"data/{name}.js").write_text(
        'window.HUB_DATA=window.HUB_DATA||{};HUB_DATA["' + name + '"]=' + json.dumps(data) + ";\n",
        encoding="utf-8",
    )


@pytest.fixture
def built(mined_world: Project, tmp_path: Path) -> Path:
    ui = tmp_path / "ui"
    report = hb.build_static(mined_world, ui)
    assert not report.errors, report.errors
    return ui


def _chapters(dom: str) -> list[str]:
    return re.findall(r'<section class="ch[^"]*" id="(ch-[a-z0-9-]+)"', dom)


@pytest.mark.parametrize("page", ["flow", "pipeline"])
def test_story_view_has_numbered_chapters_and_no_script_error(
    page: str, built: Path, tmp_path: Path
) -> None:
    result = _drive(built / f"{page}.html")
    assert result["done"] and not result["errors"], result["errors"][:5]
    dom = _dom(f"file://{built}/{page}.html", tmp_path)
    ids = _chapters(dom)
    assert len(ids) >= 2, ids
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, len(ids) + 1)]
    assert 'class="ch-nav"' in dom
    assert "ch-hb-row" in dom or "<svg" in dom


def test_flow_story_numbers_equal_the_payload(built: Path, tmp_path: Path) -> None:
    flow = _payload(built, "flow")
    flat = _text(_dom(f"file://{built}/flow.html", tmp_path))
    prisma = flow["prisma"]
    assert f"{flow['identified']:,} records were identified" in flat
    assert f"{prisma['screened']:,} of {flow['identified']:,} records screened" in flat
    ft = prisma.get("full_text") or {}
    if ft.get("included") is not None:
        assert f"{ft['included']:,} included" in flat
    for g in flow["groups"]:
        if g["n"] > 0:
            assert f"{g['n']:,} of {flow['groups_sum']:,}" in flat, g["key"]


def test_pipeline_story_numbers_equal_the_payload(built: Path, tmp_path: Path) -> None:
    pipe = _payload(built, "pipeline")
    flat = _text(_dom(f"file://{built}/pipeline.html", tmp_path))
    st = {s["key"]: s for s in pipe["stations"]}
    if "screen" in st and st["screen"]["of"]:
        assert f"{st['screen']['n']:,} of {st['screen']['of']:,}" in flat
    if "search" in st:
        assert f"{st['search']['n']:,}" in flat
    if pipe["heartbeat"]:
        total = sum(c for _day, c in pipe["heartbeat"])
        assert f"{total:,}" in flat


@pytest.mark.parametrize("page", ["flow", "pipeline"])
def test_reduced_motion_shows_every_chapter_at_once(page: str, built: Path, tmp_path: Path) -> None:
    dom = _dom(f"file://{built}/{page}.html", tmp_path, "--force-prefers-reduced-motion")
    assert _chapters(dom)
    assert "ch-js" not in dom  # the hidden-until-scrolled state is never armed
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


@pytest.mark.parametrize("page", ["flow", "pipeline"])
def test_the_hidden_state_never_removes_content_from_the_tree(page: str) -> None:
    css = (Path(__file__).parent.parent / "src/factory/hub_ui/kit.css").read_text(encoding="utf-8")
    block = css[css.index("chapter kit") :]
    assert "display:none" not in block.split("@media (max-width:900px)")[0]
    assert "visibility:hidden" not in block
    assert "prefers-reduced-motion:reduce" in block


def test_neutral_project_loses_the_chapters_it_has_no_data_for(built: Path, tmp_path: Path) -> None:
    pipe = _payload(built, "pipeline")
    pipe["stations"] = [
        {
            "key": "search",
            "label": "Harvest",
            "n": 40,
            "of": None,
            "page": "sources",
            "pct": None,
            "pending": None,
            "sub": "items gathered",
        }
    ]
    pipe["heartbeat"] = []
    pipe["timeline"] = {}
    pipe["stages"] = []
    pipe["activity"]["passes"] = []
    _rewrite(built, "pipeline", pipe)
    dom = _dom(f"file://{built}/pipeline.html", tmp_path)
    flat = _text(dom[dom.index('id="pl-story"') :])
    assert _chapters(dom) == ["ch-screened"]
    assert "40 items gathered" in flat and "Harvest" in flat
    for word in ("Miner passes", "What the miners have read", "Extraction", "failed to load"):
        assert word not in flat, word


def test_pipeline_over_time_draws_one_plot_per_stage(built: Path, tmp_path: Path) -> None:
    pipe = _payload(built, "pipeline")
    tl = pipe["timeline"]
    shown = [k for k, v in tl["stages"].items() if any(v)]
    assert shown
    dom = _dom(f"file://{built}/pipeline.html", tmp_path)
    labels = re.findall(r'aria-label="([^"]+ per (?:day|month))"', dom)
    assert len(labels) >= len(shown), (labels, shown)
    flat = _text(dom[dom.index('id="ch-activity"') :])
    for k in shown:
        assert f"{sum(tl['stages'][k]):,}" in flat, k
