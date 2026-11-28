"""The Screening tab of the Flow page as chapters (HUB_CH kit), in headless Chromium.

A built hub (the `mined_world` fixture) is loaded at `flow.html#tab=screening`. The chapters' figures must
equal the payloads, reduced motion shows everything, a script error fails, the old tables sit behind a
"Details" toggle whose state is in the hash, and a payload missing a section loses that chapter.
Skipped without chromium.
"""

# ruff: noqa: E501, F811  (fixtures)

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from tests.test_hub_build import mined_world, world  # noqa: F401  (fixtures)
from tests.test_hub_payloads_flow import listed_miners  # noqa: F401  (fixture)
from tests.test_hub_ui_chapters_pages import (
    _chapters,
    _dom,
    _payload,
    _rewrite,
    _text,
    built,  # noqa: F401  (fixture)
)

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(shutil.which("chromium") is None, reason="chromium is not on PATH"),
]


def _url(ui: Path, hash_: str = "tab=screening") -> str:
    return f"file://{ui}/flow.html#{hash_}"


def _flat(dom: str) -> str:
    return _text(dom)


def test_screening_tab_has_numbered_chapters_and_no_error(built: Path, tmp_path: Path) -> None:
    dom = _dom(_url(built), tmp_path)
    assert "failed to load" not in dom
    ids = _chapters(dom)
    assert ids and ids[0] == "ch-ta", ids
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, len(ids) + 1)]
    assert 'class="ch-nav"' in dom and "ch-hb-row" in dom
    assert 'id="scr-det"' in dom


def test_screening_chapter_numbers_equal_the_payload(built: Path, tmp_path: Path) -> None:
    flow = _payload(built, "flow")["prisma"]
    sc = _payload(built, "screening")
    flat = _flat(_dom(_url(built), tmp_path))
    ex = sum(flow["excluded"].values())
    assert f"{flow['screened']:,}" in flat
    assert f"{flow['included']:,} of {flow['screened']:,} records passed" in flat
    assert f"{ex:,} of {flow['screened']:,} were excluded" in flat
    for crit, n in flow["excluded"].items():
        if n and ex:
            assert f"{n:,} of {ex:,}" in flat, crit
    two = [t for t in sc["two_screeners"] if t["n"] > 0]
    if two:
        assert "do two readers see the same papers" in flat.lower()
        assert any(f"{t['agree']:,} of {t['n']:,}" in flat for t in two)
    ft = flow.get("full_text") or {}
    if ft.get("sought"):
        assert f"{ft['sought']:,} of {flow['included']:,} sought" in flat


def test_reduced_motion_shows_every_chapter_at_once(built: Path, tmp_path: Path) -> None:
    dom = _dom(_url(built), tmp_path, "--force-prefers-reduced-motion")
    assert _chapters(dom)
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_details_toggle_state_lives_in_the_hash(built: Path, tmp_path: Path) -> None:
    closed = _dom(_url(built), tmp_path)
    assert 'aria-expanded="false"' in closed
    assert "Ranked screening" not in closed and 'id="two"' not in closed
    opened = _dom(_url(built, "tab=screening&details=1"), tmp_path)
    assert 'aria-expanded="true"' in opened and 'id="two"' in opened
    old_link = _dom(_url(built, "tab=screening&stage=title-abstract|screening"), tmp_path)
    assert 'id="two"' in old_link  # earlier hash links still open the tables


def test_story_tab_and_hash_links_are_unchanged(built: Path, tmp_path: Path) -> None:
    dom = _dom(_url(built, ""), tmp_path)
    assert 'id="fl-story"' in dom and 'id="fl-scr"' not in dom
    where = _dom(_url(built, "tab=where"), tmp_path)
    assert 'id="fl-scr"' not in where and "failed to load" not in where


def test_neutral_payload_drops_chapters_it_has_no_data_for(built: Path, tmp_path: Path) -> None:
    sc = _payload(built, "screening")
    sc["two_screeners"] = []
    sc["panel"]["checks"] = []
    sc["panel"]["calibration"] = {"drawn": 0, "labelled": 0, "required": False, "passed": {}}
    sc["ranked_curve"]["points"] = []
    _rewrite(built, "screening", sc)
    flow = _payload(built, "flow")
    flow["prisma"]["full_text"] = {}
    _rewrite(built, "flow", flow)
    dom = _dom(_url(built), tmp_path)
    assert "failed to load" not in dom
    ids = _chapters(dom)
    assert ids == ["ch-ta"], ids
    flat = _flat(dom[dom.index('id="fl-scr"') :])
    for word in ("Agreement", "Calibration", "Full text", "Checks", "Ranking"):
        assert f"· {word}" not in flat, word
