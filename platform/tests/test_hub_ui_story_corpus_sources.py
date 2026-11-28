"""The Corpus and Sources "Story" tabs (chapters, plots, scope, reduced motion) in headless Chromium.

A built hub (the `mined_world` fixture) has its corpus and sources payloads rewritten with known numbers; the
story view must show numbered chapters whose figures equal those payloads (computed, never typed), follow the
project's own facets, follow the scope bar, show everything at once under reduced motion, raise no script
error, and leave a chapter out when the payload lacks its data. Skipped without chromium.
"""

# ruff: noqa: E501, F811  (fixtures)

from __future__ import annotations

import copy
import re
import shutil
from collections import Counter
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

MONTHS = ["2026-03"] * 3 + ["2026-04"] * 2 + ["2026-06"] * 4 + ["2026-07"] * 3
LAYERS = ["core"] * 5 + ["benchmark"] * 3 + ["unlayered"] * 4
KINDS = ["alpha", "beta", "gamma"]


def pct(n: int, of: int) -> str:
    """The kit's whole-percent text (round half up, '<1%' for a small non-zero share)."""
    p = int(100 * n / of + 0.5)
    return "<1%" if p == 0 and n > 0 else f"{p}%"


def _dim(key: str, label: str) -> dict[str, Any]:
    return {
        "description": f"{label} of the paper.",
        "field": key,
        "key": key,
        "label": label,
        "renamed": True,
        "src": "facets",
        "values": {},
    }


def _craft_corpus(ui: Path) -> list[dict[str, Any]]:
    """Twelve works over five months, three layers, two project facets of the project's own."""
    c = _payload(ui, "corpus")
    base = c["works"][0]
    year_dim = [d for d in c["dims"] if d["key"] == "year"]
    c["dims"] = [_dim("m-x.kind", "Kind of study"), _dim("m-x.mode", "Working mode"), *year_dim]
    works = []
    for i in range(12):
        w = copy.deepcopy(base)
        w.update(
            id=f"rf:w{i}",
            slug=f"w{i}",
            title=f"Paper number {i}",
            published=MONTHS[i] + "-10",
            month=MONTHS[i],
            layer=LAYERS[i],
            cited_in_corpus=i,
            doc=({"inspector": "x"} if i < 4 else None),
            mapped_from=None,
            facets={"m-x.kind": {"a": "s1", "q": "q", "v": KINDS[i % 3]}},
        )
        if i % 2 == 0:
            w["facets"]["m-x.mode"] = {"a": "s1", "q": "q", "v": "fast"}
        works.append(w)
    c["works"], c["cites"] = works, []
    _rewrite(ui, "corpus", c)
    shell = _payload(ui, "shell")
    shell["prisma"] = {"identified": 40, "included": 12, "read_in_full": 0, "screened": 40}
    _rewrite(ui, "shell", shell)
    return works


@pytest.fixture
def built(mined_world: Project, tmp_path: Path) -> Path:
    ui = tmp_path / "ui"
    report = hb.build_static(mined_world, ui)
    assert not report.errors, report.errors
    return ui


@pytest.fixture
def crafted(built: Path) -> tuple[Path, list[dict[str, Any]]]:
    return built, _craft_corpus(built)


def _titles(dom: str) -> list[str]:
    return re.findall(r'class="ch-title" id="ch-[a-z0-9-]+-t">([^<]+)<', dom)


def _story(dom: str) -> str:
    return _text(dom[dom.index('id="cstory"') :])


# ---------------------------------------------------------------- corpus


def test_corpus_story_is_the_default_and_the_papers_stay_behind_it(
    crafted: tuple[Path, list[dict[str, Any]]], tmp_path: Path
) -> None:
    ui, works = crafted
    story = _dom(f"file://{ui}/corpus.html", tmp_path)
    assert re.search(r'id="cpapers"[^>]*hidden', story)
    assert not re.search(r'id="cstory"[^>]*hidden', story)
    assert len(re.findall(r'<div class="cr"', story)) == len(
        works
    )  # the list is built, behind the tab
    papers = _dom(f"file://{ui}/corpus.html#tab=papers", tmp_path)
    assert not re.search(r'id="cpapers"[^>]*hidden', papers)
    assert re.search(r'id="cstory"[^>]*hidden', papers)
    # any filter state in the hash keeps the old links working: the papers open
    old = _dom(f"file://{ui}/corpus.html#view=list", tmp_path)
    assert not re.search(r'id="cpapers"[^>]*hidden', old)


def test_corpus_story_chapters_follow_the_projects_own_facets(
    crafted: tuple[Path, list[dict[str, Any]]], tmp_path: Path
) -> None:
    ui, _works = crafted
    dom = _dom(f"file://{ui}/corpus.html", tmp_path)
    ids = _chapters(dom[dom.index('id="cstory"') :])
    assert ids == ["ch-corpus", "ch-months", "ch-layers", "ch-facet-1", "ch-facet-2", "ch-cited"]
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, len(ids) + 1)]
    titles = _titles(dom)
    assert titles[3:5] == ["Kind of study", "Working mode"]
    assert "Technique" not in titles  # the first pilot's facets are not assumed
    assert 'class="ch-nav"' in dom


def test_corpus_story_numbers_equal_the_payload(
    crafted: tuple[Path, list[dict[str, Any]]], tmp_path: Path
) -> None:
    ui, works = crafted
    flat = _story(_dom(f"file://{ui}/corpus.html", tmp_path))
    n = len(works)
    assert f"12 papers are included, of 40 records identified ({pct(12, 40)})" in flat
    for layer, k in Counter(w["layer"] for w in works).items():
        assert f"{k} of {n} · {pct(k, n)}" in flat, layer
    for kind, k in Counter(w["facets"]["m-x.kind"]["v"] for w in works).items():
        assert f"{k} of {n} · {pct(k, n)}" in flat, kind
    fast = sum(1 for w in works if "m-x.mode" in w["facets"])
    assert f"{fast} of {n} · {pct(fast, n)}" in flat
    assert f"{n - fast} of {n} · {pct(n - fast, n)}" in flat  # the not-coded row
    assert "the busiest month was June 2026 (4)" in flat
    assert "Paper number 11" in flat and "11 citing papers" in flat
    with_text = sum(1 for w in works if w["doc"])
    assert f"{with_text} of {n} · {pct(with_text, n)}" in flat


def test_corpus_story_follows_the_scope_bar(
    crafted: tuple[Path, list[dict[str, Any]]], tmp_path: Path
) -> None:
    ui, works = crafted
    inside = [w for w in works if w["month"] >= "2026-06"]
    n = len(inside)
    assert 0 < n < len(works)
    dom = _dom(f"file://{ui}/corpus.html#scope.from=2026-06", tmp_path)
    flat = _story(dom)
    assert f"{n} of {len(works)} papers in scope" in flat
    layers = Counter(w["layer"] for w in inside)
    assert layers["core"] == 0
    assert f"0 of {n} · 0%" in flat  # a layer with no paper in scope keeps its row
    for layer in ("benchmark", "unlayered"):
        assert f"{layers[layer]} of {n} · {pct(layers[layer], n)}" in flat, layer
    kinds = Counter(w["facets"]["m-x.kind"]["v"] for w in inside)
    for kind in KINDS:
        assert f"{kinds[kind]} of {n} · {pct(kinds[kind], n)}" in flat, kind
    assert "June 2026: 4" in dom and "July 2026: 3" in dom
    assert "March 2026" not in flat and "March 2026" not in dom.split('id="cpapers"')[0]
    # the whole corpus is not what the scoped story shows
    whole = _story(_dom(f"file://{ui}/corpus.html", tmp_path))
    assert "March 2026: 3" in _dom(f"file://{ui}/corpus.html", tmp_path)
    assert whole != flat


def test_corpus_story_empty_scope_names_itself(
    crafted: tuple[Path, list[dict[str, Any]]], tmp_path: Path
) -> None:
    ui, works = crafted
    dom = _dom(f"file://{ui}/corpus.html#scope.from=2999-01", tmp_path)
    flat = _story(dom)
    assert f"0 of {len(works)} papers in scope" in flat
    assert "No paper falls in this scope" in flat and "data-scope-reset" in dom
    assert _chapters(dom[dom.index('id="cstory"') :]) == ["ch-corpus"]


def test_corpus_story_leaves_out_chapters_the_payload_has_no_data_for(
    crafted: tuple[Path, list[dict[str, Any]]], tmp_path: Path
) -> None:
    ui, _works = crafted
    c = _payload(ui, "corpus")
    for w in c["works"]:
        w["layer"], w["cited_in_corpus"], w["facets"] = "unlayered", None, {}
    _rewrite(ui, "corpus", c)
    dom = _dom(f"file://{ui}/corpus.html", tmp_path)
    ids = _chapters(dom[dom.index('id="cstory"') :])
    assert ids == ["ch-corpus", "ch-months"], ids
    assert "failed to load" not in dom


def test_corpus_story_reduced_motion_shows_everything_at_once(
    crafted: tuple[Path, list[dict[str, Any]]], tmp_path: Path
) -> None:
    ui, _works = crafted
    dom = _dom(f"file://{ui}/corpus.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) >= 5
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom[dom.index('id="cstory"') :])
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_corpus_page_clicks_raise_no_script_error(
    crafted: tuple[Path, list[dict[str, Any]]],
) -> None:
    ui, _works = crafted
    result = _drive(ui / "corpus.html")
    assert result["done"] and not result["errors"], result["errors"][:5]


# ---------------------------------------------------------------- sources


def _craft_sources(ui: Path) -> dict[str, Any]:
    s: dict[str, Any] = _payload(ui, "sources")
    se, ac = s["search"], s["acquisition"]
    q0 = se["queries"][0]

    def query(i: int, at: str, source: str, reported: int | None, got: int) -> dict[str, Any]:
        q: dict[str, Any] = copy.deepcopy(q0)
        q.update(
            id=f"qry_{i}",
            at=at,
            source=source,
            reported=reported,
            retrieved=got,
            gap=0 if reported is None else reported - got,
            runs=[],
            skipped=[],
            skipped_n=0,
            shortfall=None,
        )
        return q

    se["queries"] = [
        query(1, "2026-11-01", "arxiv", 30, 30),
        query(2, "2026-11-03", "pubmed", 12, 10),
        query(3, "2026-11-03", "stored", None, 6),
    ]
    se["identification"] = {
        "databases": {"arxiv": 30, "pubmed": 10},
        "duplicates_removed": 4,
        "other": {"citation-chase": 6, "hand-search": 0},
    }
    se["merge_tiles"] = {
        "active": 5,
        "by_rule": {"identifier:doi": 2, "title-identical": 3},
        "merges": 5,
        "records_merged": 10,
        "reverted": 1,
    }
    se["rule_counts"] = {"identifier:doi": {"active": 2}, "title-identical": {"active": 3}}
    ac.update(
        promoted=20,
        retrieved=12,
        not_retrieved=5,
        unsought=3,
        by_route={"arxiv-html": 8, "oa-pdf": 4, "pmc-jats": 0},
    )
    codes = ["no-arxiv-id", "no-arxiv-id", "no-arxiv-id", "not-open-access", "no-oa-pdf"]
    ac["works"] = [
        {
            "authors": "",
            "declared_by": None,
            "deviation": {"affects": [f"rf:m{i}"], "description": "d", "reason": "r"},
            "doi": f"10.1/{i}",
            "fetch_command": "factory fulltext fetch",
            "file_name": f"{i}.pdf",
            "id": f"rf:m{i}",
            "openalex": "",
            "published": "2026-01-01",
            "reasons": {"arxiv-html": codes[i], "oa-pdf": "no-oa-pdf"},
            "slug": f"m{i}",
            "title": f"Missing {i}",
            "venue": "",
        }
        for i in range(5)
    ]
    ac["undeclared"] = [w["id"] for w in ac["works"]]
    ac["reason_help"] = {"no-arxiv-id": "the record has no arXiv id", "no-oa-pdf": "no PDF listed"}
    _rewrite(ui, "sources", s)
    return s


@pytest.fixture
def sources(built: Path) -> tuple[Path, dict[str, Any]]:
    return built, _craft_sources(built)


def test_sources_story_is_the_first_tab_and_the_old_tabs_stay(
    sources: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _s = sources
    dom = _dom(f"file://{ui}/sources.html", tmp_path)
    assert 'data-tab="story"' in dom and 'data-tab="acquisition"' in dom
    assert _chapters(dom)
    old = _dom(f"file://{ui}/sources.html#tab=acquisition", tmp_path)
    assert not _chapters(old) and "Where the papers stand" in old
    search = _dom(f"file://{ui}/sources.html#tab=search", tmp_path)
    assert not _chapters(search) and "Searches" in search


def test_sources_story_chapters_and_numbers_equal_the_payload(
    sources: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _s = sources
    dom = _dom(f"file://{ui}/sources.html", tmp_path)
    ids = _chapters(dom)
    assert ids[:6] == ["ch-found", "ch-yield", "ch-when", "ch-overlap", "ch-fulltext", "ch-missing"]
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, len(ids) + 1)]
    flat = _text(dom)
    assert "46 records were identified from 3 sources" in flat
    assert f"30 of 46 · {pct(30, 46)}" in flat and f"6 of 46 · {pct(6, 46)}" in flat
    assert "0 of 46 · 0%" in flat  # hand search: a zero kept
    assert f"4 of 46 records were removed as duplicates ({pct(4, 46)})" in flat
    # what the sources reported against what came back (arxiv 30/30, pubmed 10/12; stored gave no total)
    assert "30 of 30 · 100%" in flat
    assert "10 of 12 · 83%" in flat
    assert "3 queries ran over 3 days" in flat
    assert "5 active merges" in flat and "2 of 5 · 40%" in flat and "3 of 5 · 60%" in flat
    assert (
        f"12 of 20 · {pct(12, 20)}" in flat and "8 of 12 · 67%" in flat and "0 of 12 · 0%" in flat
    )
    assert "3 of 5 · 60%" in flat  # no-arxiv-id: three of the five papers
    assert "no-arxiv-id" in flat


def test_sources_story_leaves_out_what_the_payload_lacks(
    sources: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, s = sources
    s["search"]["queries"] = []
    s["search"]["identification"] = {"databases": {}, "duplicates_removed": None, "other": {}}
    s["search"]["merge_tiles"] = {
        "active": 0,
        "by_rule": {},
        "merges": 0,
        "records_merged": 0,
        "reverted": 0,
    }
    s["acquisition"].update(
        promoted=0, retrieved=0, not_retrieved=0, unsought=0, works=[], undeclared=[]
    )
    s["conversion"]["documents"] = []
    _rewrite(ui, "sources", s)
    dom = _dom(f"file://{ui}/sources.html", tmp_path)
    assert _chapters(dom) == []
    flat = _text(dom)
    assert "No search, identification or retrieval figure is recorded yet" in flat
    assert "failed to load" not in flat


def test_sources_story_reduced_motion_shows_everything_at_once(
    sources: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _s = sources
    dom = _dom(f"file://{ui}/sources.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) >= 4
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_sources_page_clicks_raise_no_script_error(sources: tuple[Path, dict[str, Any]]) -> None:
    ui, _s = sources
    result = _drive(ui / "sources.html")
    assert result["done"] and not result["errors"], result["errors"][:5]
