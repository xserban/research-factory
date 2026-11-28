"""The Miners detail "The story" tab (chapter kit) in headless Chromium.

A built fixture hub (`mined_world`: miner m-test read two included works) is loaded at a miner's detail view.
The default tab shows numbered chapters (what it read, one per group of enum fields, absence, agreement) whose
figures equal the payload; a scope shrinks the counts but never the agreement (HS-20, HS-21, HS-24); under
reduced motion everything is shown at once; the earlier views stay reachable. Skipped without chromium.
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
from factory.services import hub_payloads as hp
from factory.services.context import Project
from tests.test_hub_build import mined_world, world  # noqa: F401  (fixtures)
from tests.test_hub_payloads_flow import listed_miners  # noqa: F401  (fixture)

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(shutil.which("chromium") is None, reason="chromium is not on PATH"),
]

LATE = "2025-06"


def _dom(url: str, tmp: Path, *flags: str) -> tuple[str, str]:
    """Serialized DOM and Chromium's stderr (console messages)."""
    tmp.mkdir(parents=True, exist_ok=True)
    sink, err = tmp / "dom.html", tmp / "err.txt"
    with sink.open("wb") as fh, err.open("wb") as eh:
        proc = subprocess.Popen(
            [
                "chromium",
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                f"--user-data-dir={tmp / 'profile'}",
                "--virtual-time-budget=5000",
                "--enable-logging=stderr",
                "--v=0",
                *flags,
                "--dump-dom",
                url,
            ],
            stdout=fh,
            stderr=eh,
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
    return (
        htmllib.unescape(sink.read_text(encoding="utf-8", errors="replace")),
        err.read_text(encoding="utf-8", errors="replace"),
    )


def _text(dom: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", dom))


def _chapters(dom: str) -> list[str]:
    return re.findall(r'<section class="ch[^"]*" id="(ch-[a-z0-9-]+)"', dom)


def _chapter(dom: str, cid: str) -> str:
    m = re.search(rf'<section class="ch[^"]*" id="{cid}".*?</section>', dom, flags=re.S)
    assert m, (cid, _chapters(dom))
    return m.group(0)


def _rewrite(ui: Path, name: str, data: Any) -> None:
    text = json.dumps(data, separators=(",", ":"))
    (ui / f"data/{name}.json").write_text(text + "\n", encoding="utf-8")
    (ui / f"data/{name}.js").write_text(
        f"window.HUB_DATA=window.HUB_DATA||{{}};HUB_DATA[{json.dumps(name)}]={text};\n",
        encoding="utf-8",
    )


def _redate(node: Any, dates: dict[str, str]) -> None:
    if isinstance(node, dict):
        wid = node.get("id") if "id" in node else node.get("work")
        if "published" in node and wid in dates:
            node["published"] = dates[wid]
        for v in node.values():
            _redate(v, dates)
    elif isinstance(node, list):
        for v in node:
            _redate(v, dates)


@pytest.fixture
def built(mined_world: Project, tmp_path: Path) -> Path:
    ui = tmp_path / "ui"
    report = hb.build_static(mined_world, ui)
    assert not report.errors, report.errors
    early, late = sorted(hp.load_flow_data(mined_world).sets.included)[:2]
    dates = {early: "2024-03", late: LATE}
    for jf in sorted((ui / "data").glob("*.json")):
        data = json.loads(jf.read_text(encoding="utf-8"))
        _redate(data, dates)
        if jf.stem == "mining":
            # the fixture has one reading per work; give the miner a second reading's agreement figures
            m = data["miners"]["miners"][0]
            m["pass_b"]["works"] = 2
            fair = m["agreement"]["fairer"]
            fair["by_field"] = {
                "stance": {
                    "agreed": 2,
                    "total": 3,
                    "rate": 2 / 3,
                    "disagreements": 1,
                    "one_sided": 0,
                }
            }
            fair["overall"] = {"agreed": 2, "total": 3, "rate": 2 / 3}
        _rewrite(ui, jf.stem, data)
    return ui


def _miner(ui: Path) -> dict[str, Any]:
    mp = json.loads((ui / "data/mining.json").read_text(encoding="utf-8"))
    return mp["miners"]["miners"][0]  # type: ignore[no-any-return]


def _url(ui: Path, hash_: str) -> str:
    return f"file://{ui}/miners.html#m=m-test{hash_}"


def test_default_tab_is_the_story_with_numbered_chapters_and_no_script_error(
    built: Path, tmp_path: Path
) -> None:
    dom, err = _dom(_url(built, ""), tmp_path)
    ids = _chapters(dom)
    assert ids[0] == "ch-read" and ids[-1] == "ch-agreement" and len(ids) >= 3, ids
    assert [f"{i:02d}" for i in range(1, len(ids) + 1)] == re.findall(
        r'class="ch-kick">(\d\d) ·', dom
    )
    assert 'class="ch-nav"' in dom and "failed to load" not in dom
    assert "Uncaught" not in err and "Error" not in re.sub(
        r"[^\n]*(ERROR:(gpu|dbus|bus|viz|chrome_browser)|dbus|gpu)[^\n]*", "", err
    )
    # the earlier views stay reachable: the toggle is there and the details tab still renders them
    assert 'data-t="details"' in dom and "Anatomy" not in _text(dom)
    details, _ = _dom(_url(built, "&tab=details"), tmp_path / "d")
    assert (
        "Anatomy" in _text(details)
        and 'aria-label="Values of Stance"' in details
        and not _chapters(details)
    )


def test_story_numbers_equal_the_payload(built: Path, tmp_path: Path) -> None:
    m = _miner(built)
    dom, _ = _dom(_url(built, ""), tmp_path)
    nread, ninc = (
        m["pass_a"]["works"],
        json.loads((built / "data/mining.json").read_text())["miners"]["corpus"]["included"],
    )
    read = _text(_chapter(dom, "ch-read"))
    assert (
        f"{nread:,} of {ninc:,} included papers" in read and f"{m['pass_a']['rows']:,} rows" in read
    )
    dist = m["distributions"]["stance"]
    chap = _chapter(dom, "ch-g-g1")
    flat = _text(chap)
    for v, label in (("pro", "Pro"), ("con", "Con"), ("other", "Other")):
        assert re.search(rf"{label} {dist[v]['works']} of {nread} ", flat), (label, flat[:400])
    # HS-24: a value the spec allows and no paper has stays as a row with 0
    assert re.search(rf"None 0 of {nread} ", flat)
    top = max(dist.items(), key=lambda kv: kv[1]["works"])[1]["works"]
    assert f"{top} of {nread} papers" in flat
    ag = _text(_chapter(dom, "ch-agreement"))
    by = {k: v for k, v in m["agreement"]["fairer"]["by_field"].items() if v["total"] > 0}
    assert by
    for name, f in by.items():
        assert re.search(rf"{name.capitalize()} {f['agreed']} of {f['total']} ", ag), (
            name,
            ag[:500],
        )


def test_scope_shrinks_counts_and_leaves_agreement_unchanged(built: Path, tmp_path: Path) -> None:
    whole, _ = _dom(_url(built, ""), tmp_path / "a")
    scoped, _ = _dom(_url(built, f"&scope.from={LATE}"), tmp_path / "b")
    assert "of the papers this miner read" not in _text(_chapter(whole, "ch-read"))
    assert "1 of 2 of the papers this miner read" in _text(_chapter(scoped, "ch-read"))
    g = _text(_chapter(scoped, "ch-g-g1"))
    assert (
        re.search(r"Pro 0 of 1 ", g)
        and re.search(r"Con 0 of 1 ", g)
        and re.search(r"Other 1 of 1 ", g)
    )
    a, b = _text(_chapter(whole, "ch-agreement")), _text(_chapter(scoped, "ch-agreement"))
    assert "whole pass, not scoped" not in a and "whole pass, not scoped" in b
    assert re.sub(r"\s+", " ", b.replace("whole pass, not scoped", "")).strip() == a.strip()
    empty, _ = _dom(_url(built, "&scope.from=2030-01"), tmp_path / "c")
    e = _text(_chapter(empty, "ch-g-g1"))
    assert (
        re.search(r"Pro 0 ", e) and re.search(r"Other 0 ", e) and "No paper in scope records" in e
    )
    assert "failed to load" not in empty


def test_reduced_motion_shows_every_chapter_at_once(built: Path, tmp_path: Path) -> None:
    dom, _ = _dom(_url(built, ""), tmp_path, "--force-prefers-reduced-motion")
    assert _chapters(dom) and "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_absence_chapter_and_group_cap_are_derived_from_the_payload(
    built: Path, tmp_path: Path
) -> None:
    mp = json.loads((built / "data/mining.json").read_text(encoding="utf-8"))
    m = mp["miners"]["miners"][0]
    ids = m["distributions"]["stance"]["pro"]["ids"]
    # a not-stated value on the stance field, and 8 single-field loss_* groups plus 8 more groups
    m["how_reads"]["absence_values"] = ["not-stated"]
    m["fields"][0]["values"] = ["pro", "con", "none", "not-stated"]
    m["distributions"]["stance"]["not-stated"] = {"ids": ids, "rows": 1, "works": len(ids)}
    extra = [
        {
            "compared": False,
            "desc": "",
            "group": f"loss_{c}",
            "name": f"loss_{c}",
            "required": False,
            "type": "enum",
            "values": ["yes", "no"],
        }
        for c in "abcd"
    ]
    extra += [
        {
            "compared": False,
            "desc": "",
            "group": f"grp{i}",
            "name": f"f{i}",
            "required": False,
            "type": "enum",
            "values": ["yes", "no"],
        }
        for i in range(9)
    ]
    m["fields"] += extra
    for f in extra:
        m["distributions"][f["name"]] = {"yes": {"ids": ids, "rows": len(ids), "works": len(ids)}}
    _rewrite(built, "mining", mp)
    dom, _ = _dom(_url(built, ""), tmp_path)
    ch = _chapters(dom)
    assert "ch-absence" in ch and "ch-g-p-loss" in ch and "ch-g-other" in ch
    assert len(ch) <= 1 + 6 + 1 + 1, ch
    n = m["pass_a"]["works"]
    assert re.search(rf"Stance {len(ids)} of {n} ", _text(_chapter(dom, "ch-absence")))
    loss = _text(_chapter(dom, "ch-g-p-loss"))
    assert "Loss a" in loss and "Loss d" in loss and "covers 4 fields" in loss
