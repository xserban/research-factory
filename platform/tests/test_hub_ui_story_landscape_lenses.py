"""The Landscape and Lenses "story" tabs (chapters, plots, scope, neutrality, reduced motion) in headless Chromium.

A built hub (the `mined_world` fixture) has its `landscape` and `lenses` payloads replaced by known numbers; the
story view must show numbered chapters whose figures equal those payloads (computed, never typed), follow the
scope bar where the figure can be recomputed and carry the "whole corpus" label where it cannot, leave a chapter
out when the payload lacks its data (a project with other taxonomies, or none), keep every older link opening the
older view, show everything at once under reduced motion and raise no script error. Skipped without chromium.
"""

# ruff: noqa: E501, F811  (fixtures)

from __future__ import annotations

import copy
import json
import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from factory.services import hub_build as hb
from factory.services import hub_landscape as hl
from factory.services.context import Project
from factory.services.technique_graph import Inputs
from tests.test_hub_build import mined_world, world  # noqa: F401  (fixtures)
from tests.test_hub_landscape import data as landscape_data
from tests.test_hub_payloads_flow import listed_miners  # noqa: F401  (fixture)
from tests.test_hub_ui_chapters_pages import _chapters, _dom, _payload, _rewrite, _text
from tests.test_hub_ui_clicks import _drive
from tests.test_hub_ui_scope_pages_a import spread

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(shutil.which("chromium") is None, reason="chromium is not on PATH"),
]


def pct(n: int, of: int) -> str:
    """The kit's whole-percent text (round half up, '<1%' for a small non-zero share)."""
    p = int(100 * n / of + 0.5)
    return "<1%" if p == 0 and n > 0 else f"{p}%"


@pytest.fixture
def built(mined_world: Project, tmp_path: Path) -> Path:
    ui = tmp_path / "ui"
    report = hb.build_static(mined_world, ui)
    assert not report.errors, report.errors
    return ui


# ---------------------------------------------------------------- landscape

CUT = "2022-01"


@pytest.fixture
def land(built: Path) -> tuple[Path, dict[str, Any]]:
    payload, uses = hl.landscape_payloads(landscape_data())
    _rewrite(built, "landscape", payload)
    _rewrite(built, "landscape_uses", uses)
    return built, payload


def _expect(p: dict[str, Any], cut: str | None = None) -> dict[str, Any]:
    """What the story must show, from the payload's compact rows only (all layers, every evidence level)."""
    ins = {
        i
        for i, w in enumerate(p["works"])
        if cut is None or (w["published"] and w["published"][:7] >= cut)
    }
    rows = [r for r in p["rows"] if r[1] in ins]
    cat = p["catalogue"]
    by_a: dict[int, set[int]] = {}
    by_w: dict[int, set[int]] = {}
    for a, w, _e, _s in rows:
        by_a.setdefault(a, set()).add(w)
        by_w.setdefault(w, set()).add(a)
    pairs: Counter[tuple[int, int]] = Counter()
    for s in by_w.values():
        ordered = sorted(s)
        for i, x in enumerate(ordered):
            for y in ordered[i + 1 :]:
                pairs[(x, y)] += 1
    minco = p["default"]["min_co_works"]
    per_stage = {}
    for st in p["stage_order"]:
        per_stage[st] = len({w for a, w, _e, _s in rows if cat[a]["stage"] == st})
    dated = [
        (p["works"][w]["published"], p["works"][w]["id"], a)
        for a, w, _e, _s in rows
        if p["works"][w]["published"]
    ]
    cand = p["candidates"]
    return {
        "N": len(by_w),
        "by_a": {cat[a]["name"]: len(s) for a, s in by_a.items()},
        "used": len(by_a),
        "cat": len(cat),
        "pairs": sum(1 for v in pairs.values() if v >= minco),
        "top_pair": max((v for v in pairs.values() if v >= minco), default=0),
        "per_stage": per_stage,
        "earliest": min(dated)[0] if dated else None,
        "cands": sum(g["total"] for g in cand["gaps"])
        + cand["combinations"]["total"]
        + cand["challenges"]["total"],
    }


def test_landscape_story_is_the_default_and_every_older_link_opens_the_old_view(
    land: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = land
    story = _dom(f"file://{ui}/landscape.html", tmp_path)
    assert _chapters(story) and 'id="lsTabs"' in story and "papers use" not in _text(story)
    for h in ("#tab=full", "#layer=all", "#ev=own-ablation", "#a=ide-01"):
        old = _dom(f"file://{ui}/landscape.html{h}", tmp_path)
        assert not _chapters(old), h
    full = _text(_dom(f"file://{ui}/landscape.html#tab=full", tmp_path))
    assert "papers use" in full and "Approaches by stage" in full
    assert "Landscape" in _text(_dom(f"file://{ui}/landscape.html#a=ide-01", tmp_path))


def test_landscape_story_chapters_and_numbers_equal_the_payload(
    land: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, p = land
    e = _expect(p)
    assert e["N"] > 0 and e["pairs"] > 0 and e["cands"] > 0
    dom = _dom(f"file://{ui}/landscape.html", tmp_path)
    ids = _chapters(dom)
    assert ids == ["ch-approaches", "ch-together", "ch-stages", "ch-earliest", "ch-candidates"]
    assert re.findall(r'class="ch-kick">(\d\d) ·', dom) == [f"{i:02d}" for i in range(1, 6)]
    flat = _text(dom)
    assert (
        f"{e['used']} of {e['cat']} approaches ({pct(e['used'], e['cat'])}) are used by at least one of the {e['N']} papers"
        in flat
    )
    for name in e["by_a"]:
        assert name in flat
    top = max(e["by_a"].values())
    assert f"{top} of {e['N']} · {pct(top, e['N'])}" in flat
    assert f"{e['pairs']} pair" in flat and f"({e['top_pair']} papers)" in flat
    for st, n in e["per_stage"].items():
        assert f"{n} of {e['N']} · {pct(n, e['N'])}" in flat, st
    assert f"({e['earliest']}), the first to use" in flat
    assert f"{e['cands']} candidate" in flat
    # the page's own matrix lead is not in the story, the story is not in the matrix
    assert "papers use" not in flat


def test_landscape_story_follows_the_scope_and_labels_the_servers_lists(
    land: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, p = land
    whole, cut = _expect(p), _expect(p, CUT)
    assert 0 < cut["N"] < whole["N"]
    dom = _dom(f"file://{ui}/landscape.html#scope.from={CUT}", tmp_path)
    flat = _text(dom)
    assert f"at least one of the {cut['N']} papers in scope" in flat
    assert f"{cut['used']} of {cut['cat']} approaches" in flat
    assert f"({cut['earliest']}), the first to use" in flat
    assert cut["earliest"] != whole["earliest"] or cut["N"] != whole["N"]
    # the server's candidate lists cannot be cut: labelled, and only while a scope is set
    assert dom.count('data-kind="corpus"') >= 1 and "whole corpus" in dom
    assert (
        'data-kind="corpus"'
        not in _dom(f"file://{ui}/landscape.html", tmp_path).split('id="lsStory"')[1]
    )


def test_landscape_story_empty_scope_names_itself(
    land: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, p = land
    dom = _dom(f"file://{ui}/landscape.html#scope.from=2999-01", tmp_path)
    assert "No paper falls in this scope" in dom and "data-scope-reset" in dom
    assert not _chapters(dom)
    assert f"0 of {len(p['works'])} papers in scope" in _text(dom)


def test_landscape_story_says_what_is_missing_when_the_payload_is_empty(
    built: Path, tmp_path: Path
) -> None:
    payload, uses = hl.landscape_payloads(
        Inputs(catalogue={}, rows=(), stages=(), works={}, cites=())
    )
    _rewrite(built, "landscape", payload)
    _rewrite(built, "landscape_uses", uses)
    dom = _dom(f"file://{built}/landscape.html", tmp_path)
    flat = _text(dom)
    assert not _chapters(dom)
    assert "No chapter can be drawn yet" in flat and "technique miners" in flat
    assert "failed to load" not in flat and "not ready" not in flat


def test_landscape_story_assumes_no_taxonomy_of_its_own(
    land: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, p = land
    text = json.dumps(p)
    for old, new in (
        ("ideation", "alpha-phase"),
        ("experiment", "beta-phase"),
        ("Tournament ranking", "Zed rule"),
    ):
        text = text.replace(old, new)
    other = json.loads(text)
    _rewrite(ui, "landscape", other)
    dom = _dom(f"file://{ui}/landscape.html", tmp_path)
    flat = _text(dom)
    assert len(_chapters(dom)) == 5
    assert "alpha" in flat.lower() and "Zed rule" in flat
    assert "Ideation" not in flat and "Tournament" not in flat


def test_landscape_story_reduced_motion_shows_everything_at_once(
    land: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = land
    dom = _dom(f"file://{ui}/landscape.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) == 5 and "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom[dom.index('id="lsStory"') :])
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_landscape_page_clicks_raise_no_script_error(land: tuple[Path, dict[str, Any]]) -> None:
    ui, _p = land
    result = _drive(ui / "landscape.html")
    assert result["done"] and not result["errors"], result["errors"][:5]


# ---------------------------------------------------------------- lenses

NC = "Not coded"
TECH = ["contrastive-image-text", "next-token-captioning", "supervised-labels"]
ARCH = ["frozen", "lora"]


def _lenses(ui: Path, ids: list[str]) -> dict[str, Any]:
    """A lenses payload with known numbers, over the values of a project that is not the first pilot's."""
    lz: dict[str, Any] = _payload(ui, "lenses")
    lz["n"] = 12
    lz["matrix"] = {
        "row_dim": "technique",
        "col_dim": "architecture",
        "rows": [*TECH, NC],
        "cols": [*ARCH, NC],
        "observed": [[5, 1, 0], [2, 0, 1], [0, 1, 0], [0, 0, 1]],
        "expected": [[1.0] * 3] * 4,
        "residuals": [[0.0] * 3] * 4,
        "row_totals": [6, 3, 1, 1],
        "col_totals": [7, 2, 2],
        "row_not_coded": 1,
        "col_not_coded": 2,
        "n": 12,
    }
    lz["matrices"] = {}
    lz["association"] = [
        {"a": "technique", "b": "architecture", "n": 9, "v": 0.71},
        {"a": "technique", "b": "layer", "n": 12, "v": 0.32},
    ]
    lz["chains"] = {
        "dims": ["technique", "architecture", "span", "human"],
        "columns": [
            [["contrastive-image-text", 6], ["next-token-captioning", 3], ["Rest", 1], [NC, 2]],
            [["frozen", 7], ["lora", 2], [NC, 3]],
            [["labels", 4], [NC, 8]],
            [["both", 5], [NC, 7]],
        ],
        "links": [[["a", "b", 3, []]], [["b", "c", 2, []]], [["c", "d", 1, []]]],
        "n": 12,
    }
    per = ["2023", "2024", "2025"]
    cnt = {
        "2023": {"contrastive-image-text": 2, "supervised-labels": 1},
        "2024": {"contrastive-image-text": 3, "next-token-captioning": 1},
        "2025": {"next-token-captioning": 2, "contrastive-image-text": 1, NC: 2},
    }
    tot = {p: sum(c.values()) for p, c in cnt.items()}
    lz["trends"] = {
        "year": {
            "by": "year",
            "dim": "technique",
            "periods": per,
            "counts": cnt,
            "totals": tot,
            "shares": {p: {v: n / tot[p] for v, n in c.items()} for p, c in cnt.items()},
            "undated": 1,
            "values": [*TECH, NC],
        },
        "half": lz["trends"]["half"],
    }
    lz["adoption"] = {
        "cells": [
            {"technique": "t-a", "period": "2023H1", "works": 3, "stage": "s1", "ids": []},
            {"technique": "t-a", "period": "2024H1", "works": 2, "stage": "s1", "ids": []},
            {"technique": "t-b", "period": "2024H1", "works": 4, "stage": "s2", "ids": []},
        ],
        "first_seen": {"t-a": "2023H1", "t-b": "2024H1"},
        "labels": {"t-a": "Technique A", "t-b": "Technique B"},
        "periods": ["2023H1", "2023H2", "2024H1"],
        "stages": ["s1", "s2"],
        "techniques": ["t-a", "t-b"],
        "unlisted": [],
        "undated_records": 0,
        "works_with_records": 9,
        "coverage_note": "9 works have technique records.",
    }
    lz["icicle"] = {
        "name": "All works",
        "count": 12,
        "dims": ["layer", "technique", "architecture"],
        "children": [
            {"name": "core", "count": 7, "children": []},
            {"name": "applied", "count": 4, "children": []},
            {"name": NC, "count": 1, "children": []},
        ],
    }
    cited = [9, 4, 3, 1, 0, 0]
    total = sum(cited)
    lz["influence"] = {
        "gini": 0.62,
        "total_citations": total,
        "items": [
            {
                "id": i,
                "cited_here": c,
                "layer": "core",
                "published": "",
                "share": c / total,
                "year": 2026,
            }
            for i, c in zip(ids, cited, strict=False)
        ],
    }
    lz["methods"] = {
        **lz.get("methods", {}),
        "design_matrix": "Works are counted by two fields.",
        "association": "Cramers V.",
        "chains": "Works flow across fields.",
        "trends": "Works per year.",
        "technique_adoption": "Works per half-year.",
        "icicle": "Works nested.",
        "influence": "Citation shares.",
    }
    _rewrite(ui, "lenses", lz)
    return lz


@pytest.fixture
def lenses(built: Path) -> tuple[Path, dict[str, Any], dict[str, str | None]]:
    pub = spread(built)
    shell = _payload(built, "shell")
    ids = [w["id"] for w in shell["works"]][:6]
    return built, _lenses(built, ids), pub


def _tip(dom: str, text: str) -> bool:
    return f'data-tip="{text}' in dom or f'aria-label="{text}' in dom


def test_lenses_story_is_the_default_and_every_lens_link_opens_the_old_view(
    lenses: tuple[Path, dict[str, Any], dict[str, str | None]], tmp_path: Path
) -> None:
    ui, _lz, _pub = lenses
    story = _dom(f"file://{ui}/lenses.html", tmp_path)
    assert _chapters(story) and 'id="lzTabs"' in story and 'class="lens-sw"' not in story
    for h in (
        "#lens=assoc",
        "#lens=matrix&rows=technique",
        "#view=assoc",
        "#tab=lenses",
        "#lens=swarm",
    ):
        old = _dom(f"file://{ui}/lenses.html{h}", tmp_path)
        assert not _chapters(old), h
        assert 'class="lens-sw"' in old, h
    # the chapter pills are buttons: they never change the hash into a lens
    assert 'data-go="ch-matrix"' in story


def test_lenses_story_has_one_chapter_per_lens_with_data_and_numbers_equal_the_payload(
    lenses: tuple[Path, dict[str, Any], dict[str, str | None]], tmp_path: Path
) -> None:
    ui, lz, _pub = lenses
    dom = _dom(f"file://{ui}/lenses.html", tmp_path)
    assert _chapters(dom) == [
        "ch-matrix",
        "ch-assoc",
        "ch-chains",
        "ch-time",
        "ch-adopt",
        "ch-icicle",
        "ch-swarm",
    ]
    assert re.findall(r'class="ch-kick">(\d\d) ·', dom) == [f"{i:02d}" for i in range(1, 8)]
    flat = _text(dom)
    # design space: the biggest cell, without the not-coded rows
    assert "Contrastive image text with frozen is the biggest group: 5 papers" in flat
    assert f"5 of 12 · {pct(5, 12)}" in flat and f"2 of 12 · {pct(2, 12)}" in flat
    # association (not whole numbers): bars from zero
    assert "V is 0.71 across 9 papers" in flat and "0.71" in flat and "0.32" in flat
    # chains: the five most common values of each field, the pooled rest left out
    assert "6 of 12 · 50%" in flat and "7 of 12 · " in flat
    # trends: three years, stacked by value, with the lens's own lead
    assert "is gaining ground" in flat
    for year, n in {"2023": 3, "2024": 4, "2025": 5}.items():
        assert re.search(rf'aria-label="{year}: {n} \(', dom) or re.search(
            rf'aria-label="{year}: {n}"', dom
        ), year
    # adoption and taxonomy
    assert (
        "Technique A is the most used technique" in flat
        and f"5 of 9 · {pct(5, 9)}" in flat
        and "4 of 9" in flat
    )
    assert f"7 of 12 · {pct(7, 12)}" in flat and "Not coded" in flat
    # influence: the ten most-cited papers hold every citation of this payload
    total = lz["influence"]["total_citations"]
    assert re.search(rf"\b9 {pct(9, total)} of citations", flat)
    assert "receive 100% of the citations within this review" in flat
    assert "6 papers" in flat
    # every chapter links into its full lens
    for lens in ("matrix", "assoc", "chains", "time", "adopt", "icicle", "swarm"):
        assert f'href="#lens={lens}"' in dom, lens


def test_lenses_story_follows_the_scope_only_where_the_lens_does(
    lenses: tuple[Path, dict[str, Any], dict[str, str | None]], tmp_path: Path
) -> None:
    ui, _lz, pub = lenses
    months = sorted({p[:7] for p in pub.values() if p})
    cut = months[len(months) // 2]
    ids = [i["id"] for i in _payload(ui, "lenses")["influence"]["items"]]
    inside = [i for i in ids if pub.get(i) and (pub[i] or "")[:7] >= cut]
    assert 0 < len(inside) < len(ids)
    whole = _dom(f"file://{ui}/lenses.html", tmp_path)
    scoped = _dom(f"file://{ui}/lenses.html#scope.from={cut}", tmp_path)
    flat = _text(scoped)
    assert f"{len(inside)} papers in scope" in flat and "6 papers" in _text(whole)
    assert 'data-kind="corpus"' not in whole.split('id="lzStory"')[1].split("lz-more")[0]
    # six lenses count the whole corpus: labelled; influence is recomputed: not
    story = scoped.split('id="lzStory"')[1]
    labelled = [c for c in story.split('<section class="ch') if 'data-kind="corpus"' in c]
    assert len(labelled) == 6, len(labelled)
    swarm = story.split('id="ch-swarm"')[1]
    assert 'data-kind="corpus"' not in swarm.split("</section>")[0]


def test_lenses_story_empty_scope_names_itself(
    lenses: tuple[Path, dict[str, Any], dict[str, str | None]], tmp_path: Path
) -> None:
    ui, _lz, _pub = lenses
    dom = _dom(f"file://{ui}/lenses.html#scope.from=2999-01", tmp_path)
    assert "No paper falls in this scope" in dom and "data-scope-reset" in dom
    ids = _chapters(dom)
    assert (
        "ch-swarm" not in ids and "ch-matrix" in ids
    )  # influence has no paper; the server counts stay


def test_lenses_story_leaves_out_what_the_payload_lacks_and_survives_other_shapes(
    lenses: tuple[Path, dict[str, Any], dict[str, str | None]], tmp_path: Path
) -> None:
    ui, lz, _pub = lenses
    lz["adoption"]["cells"] = []
    lz["influence"]["items"] = []
    lz["chains"]["dims"] = [
        "technique",
        "architecture",
    ]  # the lens's own lead needs four: the chapter keeps a plain lead
    lz["chains"]["columns"] = lz["chains"]["columns"][:2]
    _rewrite(ui, "lenses", lz)
    dom = _dom(f"file://{ui}/lenses.html", tmp_path)
    assert _chapters(dom) == ["ch-matrix", "ch-assoc", "ch-chains", "ch-time", "ch-icicle"]
    flat = _text(dom)
    assert "12 papers, followed through 2 fields: technique, architecture" in flat
    assert "failed to load" not in flat


def test_lenses_story_says_what_is_missing_when_nothing_has_data(
    lenses: tuple[Path, dict[str, Any], dict[str, str | None]], tmp_path: Path
) -> None:
    ui, lz, _pub = lenses
    lz2 = copy.deepcopy(lz)
    lz2["matrix"].update(rows=[], cols=[], observed=[], n=0)
    lz2["association"] = []
    lz2["chains"].update(dims=[], columns=[], n=0)
    lz2["trends"]["year"].update(periods=[], counts={}, totals={}, shares={})
    lz2["adoption"]["cells"] = []
    lz2["icicle"].update(count=0, children=[])
    lz2["influence"]["items"] = []
    _rewrite(ui, "lenses", lz2)
    dom = _dom(f"file://{ui}/lenses.html", tmp_path)
    flat = _text(dom)
    assert not _chapters(dom)
    assert "No lens has data to draw yet" in flat and "coded fields of the project" in flat
    assert "failed to load" not in flat


def test_lenses_story_reduced_motion_shows_everything_at_once(
    lenses: tuple[Path, dict[str, Any], dict[str, str | None]], tmp_path: Path
) -> None:
    ui, _lz, _pub = lenses
    dom = _dom(f"file://{ui}/lenses.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) == 7 and "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom[dom.index('id="lzStory"') :])
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_lenses_page_clicks_raise_no_script_error(
    lenses: tuple[Path, dict[str, Any], dict[str, str | None]],
) -> None:
    ui, _lz, _pub = lenses
    result = _drive(ui / "lenses.html")
    assert result["done"] and not result["errors"], result["errors"][:5]
