"""The Graph, Ideas and Intuition "The story" tabs (chapters, numbers, old hash links, reduced motion) in headless Chromium.

A built hub (the `mined_world` fixture) has its graph, ideas and intuition payloads rewritten with known numbers; the
story view must show numbered chapters whose figures equal those payloads (computed, never typed), keep the old views
behind their tabs and hash links, leave out chapters the payload has no data for, say plainly what is missing on an
empty page, show everything at once under reduced motion and raise no script error. Skipped without chromium.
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


def pct(n: int, of: int) -> str:
    p = int(100 * n / of + 0.5)
    return "<1%" if p == 0 and n > 0 else f"{p}%"


@pytest.fixture
def built(mined_world: Project, tmp_path: Path) -> Path:
    ui = tmp_path / "ui"
    report = hb.build_static(mined_world, ui)
    assert not report.errors, report.errors
    return ui


def _pressed(dom: str, tab: str) -> bool:
    return f'data-tab="{tab}" aria-pressed="true"' in dom


# ---------------------------------------------------------------- graph


def _craft_graph(ui: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    works: list[dict[str, Any]] = _payload(ui, "shell")["works"]
    assert len(works) >= 5, len(works)
    a, b, c, d = (w["id"] for w in works[:4])
    g: dict[str, Any] = _payload(ui, "graph")

    def arc(citing: str, cited: str, date: str, lag: int) -> dict[str, Any]:
        return {
            "citing": citing,
            "cited": cited,
            "citing_date": date,
            "cited_date": "2024-01-01",
            "lag_months": lag,
        }

    g["landscape"] = {
        **g.get("landscape", {}),
        "total_nodes": 60,
        "total_edges": 20,
        "nodes": [],
        "edges": [],
        "hidden_nodes": 0,
        "hidden_edges": 0,
    }
    g["river"] = [
        arc(b, a, "2025-03-01", 2),
        arc(c, a, "2025-05-01", 4),
        arc(d, a, "2025-09-01", 6),
        arc(c, b, "2026-01-01", 8),
        arc(d, b, "2026-02-01", -10),
    ]
    g["river_stats"] = {"arcs": 5, "dated": 5, "negative_lag": 1}
    g["main_path"] = {"path": [a, b, c], "dropped": [[c, a]], "spc": []}
    g["foundations"] = [
        {"id": "rf:outside-one", "count": 2, "citing": [b, c], "share": 0.4},
        {"id": "rf:outside-two", "count": 1, "citing": [b], "share": 0.2},
    ]
    g["reference_health"] = {
        "totals": {
            "resolved": 8,
            "ambiguous": 1,
            "unconfirmed": 0,
            "unresolved": 3,
            "works_without_extraction": 2,
        },
        "works": [],
    }
    g["candidates"] = {
        "items": [
            {
                "key": "ci-1",
                "title": "A cited metric paper",
                "year": 2004,
                "citing_count": 4,
                "dois": [],
                "arxivs": [],
            }
        ],
        "shown": 1,
        "total": 7,
    }
    _rewrite(ui, "graph", g)
    return g, works


def test_graph_story_is_the_default_and_old_hash_links_open_the_old_views(
    built: Path, tmp_path: Path
) -> None:
    _craft_graph(built)
    dom = _dom(f"file://{built}/graph.html", tmp_path)
    assert _pressed(dom, "story") and 'data-tab="landscape"' in dom
    assert _chapters(dom)
    for old, tab, needle in (
        ("#tab=schools", "schools", 'aria-label="Schools"'),
        ("#tab=landscape", "landscape", 'aria-label="Landscape"'),
        ("#tab=river", "river", 'aria-label="River"'),
        ("#school=s1", "landscape", 'aria-label="Landscape"'),  # no tab: the landscape, as before
    ):
        page = _dom(f"file://{built}/graph.html{old}", tmp_path)
        assert not _chapters(page), old
        assert _pressed(page, tab) and needle in page, old


def test_graph_story_chapters_and_numbers_equal_the_payload(built: Path, tmp_path: Path) -> None:
    _g, works = _craft_graph(built)
    n = len(works)
    dom = _dom(f"file://{built}/graph.html", tmp_path)
    assert _chapters(dom) == [
        "ch-links",
        "ch-connected",
        "ch-path",
        "ch-time",
        "ch-unlinked",
    ]
    assert re.findall(r'class="ch-kick">(\d\d) ·', dom) == [f"0{i}" for i in range(1, 6)]
    assert 'class="ch-nav"' in dom
    flat = _text(dom)
    assert (
        f"20 citation links join 60 works: 5 of 20 run between two papers of the review ({pct(5, 20)})."
        in flat
    )
    assert f"5 of 20 · {pct(5, 20)}" in flat and f"15 of 20 · {pct(15, 20)}" in flat
    assert f"8 of 12 · {pct(8, 12)}" in flat  # reference entries by link state
    # most connected: the first work is cited by 3, the second by 2
    assert "cited by 3 other papers of the review" in flat
    assert f"{works[0]['title']} 3 {works[1]['title']} 2" in flat
    assert f"2 of {n} · {pct(2, n)}" in flat  # the outside work cited by 2 of the review
    # the main path and the time chapter
    assert "The main path runs through 3 papers" in flat
    assert "1 link inside a citation cycle pointing backwards in time was dropped" in flat
    assert (
        f"5 of 5 citations between papers of the review are dated ({pct(5, 5)}), from 2025 to 2026"
        in flat
    )
    assert "1 citation points to a later-dated work" in flat
    # unlinked: every work other than the four that take part
    assert f"{n - 4} of {n} papers of the review have no citation link" in flat
    assert f"2 of {n} papers have no reference list extracted yet" in flat
    assert "cited metric paper" in flat and "7 cited items in all." in flat


def test_graph_story_leaves_out_what_the_payload_lacks_and_says_what_fills_it(
    built: Path, tmp_path: Path
) -> None:
    g, _works = _craft_graph(built)
    g["river"], g["river_stats"] = [], {"arcs": 0, "dated": 0, "negative_lag": 0}
    g["main_path"] = {"path": [], "dropped": [], "spc": []}
    g["landscape"]["total_edges"] = 0
    _rewrite(built, "graph", g)
    dom = _dom(f"file://{built}/graph.html", tmp_path)
    assert _chapters(dom) == []
    flat = _text(dom)
    assert "so there is no story to tell" in flat and "references_extract" in flat
    assert "failed to load" not in flat
    # links but no dates and no path: two chapters only
    g2, _w = _craft_graph(built)
    for r in g2["river"]:
        r["citing_date"] = ""
    g2["main_path"] = {"path": [], "dropped": [], "spc": []}
    _rewrite(built, "graph", g2)
    assert _chapters(_dom(f"file://{built}/graph.html", tmp_path)) == [
        "ch-links",
        "ch-connected",
        "ch-unlinked",
    ]


def test_graph_story_reduced_motion_shows_everything_at_once(built: Path, tmp_path: Path) -> None:
    _craft_graph(built)
    dom = _dom(f"file://{built}/graph.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) == 5
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_graph_page_clicks_raise_no_script_error(built: Path) -> None:
    _craft_graph(built)
    result = _drive(built / "graph.html")
    assert result["done"] and not result["errors"], result["errors"][:5]


# ---------------------------------------------------------------- ideas


def _craft_ideas(ui: Path) -> dict[str, Any]:
    i: dict[str, Any] = _payload(ui, "ideas")

    def paper(pid: str, label: str, year: str) -> dict[str, Any]:
        return {
            "id": pid,
            "kind": "paper",
            "label": label,
            "year": year,
            "in_corpus": True,
            "read": True,
            "items": [],
            "items_total": 0,
        }

    def idea(iid: str, label: str, state: str, origin: str, year: str, n: int) -> dict[str, Any]:
        return {
            "id": iid,
            "kind": "idea",
            "label": label,
            "year": year,
            "state": state,
            "origin": origin,
            "members": [f"m{k}" for k in range(n)],
            "name_item": None,
            "proposer": {"kind": None, "id": None, "model": None},
            "proposed_at": None,
            "proposal": state != "confirmed",
        }

    def rel(rid: str, kind: str, src: str, tgt: str, status: str) -> dict[str, Any]:
        return {
            "id": rid,
            "kind": kind,
            "source": src,
            "target": tgt,
            "status": status,
            "reason": None,
            "decision": None,
            "stale_reasons": [],
            "flags": [],
            "basis": None,
            "basis_item": None,
            "note": None,
            "proposer": {"kind": None, "id": None, "model": None},
            "proposed_at": None,
            "proposal": status != "confirmed",
        }

    i["empty"] = False
    i["missing"] = []
    i["counts"] = {
        "population": 10,
        "works_read": 6,
        "items": 9,
        "items_by_kind": {"base-idea": 4, "addition": 3, "limitation": 2},
        "ideas": {"confirmed": 2, "proposed": 1, "rejected": 1},
        "relations": {"stated": 3, "confirmed": 1, "inferred": 2, "stale": 0, "rejected": 1},
    }
    i["nodes"] = [
        paper("p1", "Paper One", "2023"),
        paper("p2", "Paper Two", "2024"),
        paper("p3", "Paper Three", "2025"),
        idea("ida_1", "Idea Alpha", "confirmed", "p1", "2023", 3),
        idea("ida_2", "Idea Beta", "confirmed", "p1", "2023", 2),
        idea("ida_3", "Idea Gamma", "proposed", "p2", "2024", 1),
    ]
    i["edges"] = [
        rel("r1", "builds-on", "p2", "p1", "stated"),
        rel("r2", "builds-on", "p3", "p1", "stated"),
        rel("r3", "builds-on", "p3", "p2", "confirmed"),
        rel("r4", "builds-on", "p3", "ida_1", "inferred"),
        rel("r5", "improves-on", "p2", "p1", "inferred"),
        rel("r6", "improves-on", "p3", "p2", "stated"),
        {**rel("c1", "cites", "p2", "p1", "stated"), "proposal": False},
    ]
    i["needs"], i["paths"] = [], {}
    i["omitted"] = {"nodes": 0, "edges": 0, "items": 0, "cites": 0}
    _rewrite(ui, "ideas", i)
    return i


def test_ideas_story_is_the_default_and_old_hash_links_open_the_old_views(
    built: Path, tmp_path: Path
) -> None:
    _craft_ideas(built)
    dom = _dom(f"file://{built}/ideas.html", tmp_path)
    assert _pressed(dom, "story") and 'data-tab="graph"' in dom
    assert _chapters(dom)
    for old, tab in (
        ("#tab=graph", "graph"),
        ("#tab=path", "path"),
        ("#tab=needs", "needs"),
        ("#sel=p1", "graph"),  # no tab: the graph, as before
        ("#cit=1", "graph"),
    ):
        page = _dom(f"file://{built}/ideas.html{old}", tmp_path)
        assert not _chapters(page), old
        assert _pressed(page, tab), old


def test_ideas_story_chapters_and_numbers_equal_the_payload(built: Path, tmp_path: Path) -> None:
    _craft_ideas(built)
    dom = _dom(f"file://{built}/ideas.html", tmp_path)
    assert _chapters(dom) == [
        "ch-read",
        "ch-relations",
        "ch-ideas",
        "ch-sources",
        "ch-time",
    ]
    assert re.findall(r'class="ch-kick">(\d\d) ·', dom) == [f"0{k}" for k in range(1, 6)]
    flat = _text(dom)
    assert (
        f"6 of 10 included papers were read for their contributions ({pct(6, 10)}); 9 items were recorded."
        in flat
    )
    assert (
        f"4 of 9 · {pct(4, 9)}" in flat
        and f"3 of 9 · {pct(3, 9)}" in flat
        and f"2 of 9 · {pct(2, 9)}" in flat
    )
    assert (
        f"7 relations link papers: 4 of 7 are stated in a paper or confirmed by you ({pct(4, 7)}), 2 wait for your decision."
        in flat
    )
    assert f"3 of 7 · {pct(3, 7)}" in flat  # stated
    assert f"4 of 6 · {pct(4, 6)}" in flat  # builds on, among the six listed non-citation relations
    assert "3 ideas are on record: 2 confirmed and 1 still proposed; 1 rejected." in flat
    assert "Idea Alpha 3 Idea Beta 2 Idea Gamma 1" in flat
    assert "2 papers gave rise to the listed ideas; “Paper One” most often (2)." in flat
    assert "2023" in flat and "2025" in flat
    assert "this page has no scope bar" in flat


def test_ideas_story_empty_says_what_is_missing_and_which_skill_fills_it(
    built: Path, tmp_path: Path
) -> None:
    i = _payload(built, "ideas")
    assert i["empty"] and i["missing"]
    dom = _dom(f"file://{built}/ideas.html", tmp_path)
    assert _chapters(dom) == []
    flat = _text(dom)
    assert "so there is no story to tell" in flat and "failed to load" not in flat
    assert "rf-contributions" in flat


def test_ideas_story_leaves_out_what_the_payload_lacks(built: Path, tmp_path: Path) -> None:
    i = _craft_ideas(built)
    i["counts"]["items"], i["counts"]["works_read"], i["counts"]["items_by_kind"] = 0, 0, {}
    i["counts"]["ideas"] = {"confirmed": 0, "proposed": 0, "rejected": 0}
    i["nodes"] = [n for n in i["nodes"] if n["kind"] == "paper"]
    _rewrite(built, "ideas", i)
    ids = _chapters(_dom(f"file://{built}/ideas.html", tmp_path))
    assert ids == ["ch-relations", "ch-sources", "ch-time"], ids


def test_ideas_story_reduced_motion_shows_everything_at_once(built: Path, tmp_path: Path) -> None:
    _craft_ideas(built)
    dom = _dom(f"file://{built}/ideas.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) == 5
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_ideas_page_clicks_raise_no_script_error(built: Path) -> None:
    _craft_ideas(built)
    result = _drive(built / "ideas.html")
    assert result["done"] and not result["errors"], result["errors"][:5]


# ---------------------------------------------------------------- intuition


def _craft_intuition(ui: Path) -> dict[str, Any]:
    x: dict[str, Any] = _payload(ui, "intuition")

    def item(iid: str, state: str, kind: str, subject: str, name: str, work: str) -> dict[str, Any]:
        return {
            "id": iid,
            "class": "interpretation",
            "label": f"Interpretation, {state}",
            "state": state,
            "subject": subject,
            "subject_kind": kind,
            "subject_name": name,
            "text": "An agent's reading.",
            "sources": [
                {
                    "kind": "quote",
                    "role": "evidence",
                    "work_id": work,
                    "anchor": "a1",
                    "quote": "q",
                    "reference": None,
                    "link_state": None,
                    "paragraph": "",
                    "paragraph_cut": False,
                }
            ],
            "author": "agent",
            "writer": "m",
            "session": "s",
            "source_stale": [],
            "review": None,
        }

    def concept(cid: str, name: str, ideas: int) -> dict[str, Any]:
        return {
            "id": cid,
            "class": "background-concept",
            "label": "Background concept, proposed",
            "name": name,
            "aliases": [],
            "text": "",
            "source": None,
            "ideas": [
                {"kind": "idea", "node": f"ida_{k}", "name": f"Idea {k}", "status": "confirmed"}
                for k in range(ideas)
            ],
        }

    x["empty"] = False
    x["counts"] = {
        "unreviewed": 2,
        "reviewed": 1,
        "wrong": 1,
        "superseded": 0,
        "concepts": 3,
        "confirmed_ideas": 5,
        "waiting_targets": 2,
    }
    x["queue"] = {
        "items": [
            item("int_1", "unreviewed", "idea", "ida_1", "Idea Alpha", "wP1"),
            item("int_2", "unreviewed", "paper", "wP2", "Paper Two", "wP1"),
        ],
        "omitted": 0,
    }
    x["reviewed"] = {
        "items": [item("int_3", "reviewed", "idea", "ida_2", "Idea Beta", "wP2")],
        "omitted": 0,
    }
    x["concepts"] = {
        "items": [
            concept("c1", "Contrastive learning", 3),
            concept("c2", "Scaling", 1),
            concept("c3", "Lonely notion", 0),
        ],
        "total": 3,
        "omitted": 0,
        "links_omitted": 0,
    }
    _rewrite(ui, "intuition", x)
    return x


def test_intuition_story_is_the_default_and_old_hash_links_open_the_list(
    built: Path, tmp_path: Path
) -> None:
    _craft_intuition(built)
    dom = _dom(f"file://{built}/intuition.html", tmp_path)
    assert _pressed(dom, "story") and 'data-tab="list"' in dom
    assert _chapters(dom) and "Needs your review" not in _text(dom)
    for old in ("#tab=list", "#anything=1"):
        page = _dom(f"file://{built}/intuition.html{old}", tmp_path)
        assert not _chapters(page), old
        assert _pressed(page, "list") and "Needs your review" in _text(page), old


def test_intuition_story_chapters_and_numbers_equal_the_payload(
    built: Path, tmp_path: Path
) -> None:
    _craft_intuition(built)
    dom = _dom(f"file://{built}/intuition.html", tmp_path)
    assert _chapters(dom) == ["ch-readings", "ch-layers", "ch-works", "ch-concepts"]
    assert re.findall(r'class="ch-kick">(\d\d) ·', dom) == ["01", "02", "03", "04"]
    flat = _text(dom)
    assert (
        f"4 interpretations are on record: 1 of 4 reviewed right ({pct(1, 4)}), 2 still need your review."
        in flat
    )
    assert f"2 of 4 · {pct(2, 4)}" in flat and f"1 of 4 · {pct(1, 4)}" in flat
    assert "5 confirmed ideas; 2 waiting for an interpretation." in flat
    assert (
        "3 listed interpretations fall into 2 layers; 2 are about an idea and 1 about a paper."
        in flat
    )
    assert f"2 of 3 · {pct(2, 3)}" in flat  # about an idea
    # the works: wP1 quoted twice, wP2 once as subject and once as a quote source
    assert "2 papers are the subject of, or quoted in, a listed interpretation" in flat
    assert (
        "3 background concepts are recorded; “Contrastive learning” is used by the most ideas (3)."
        in flat
    )
    assert f"1 of 3 listed concepts are used by no idea yet ({pct(1, 3)})" in flat


def test_intuition_story_empty_says_what_is_missing_and_which_tool_fills_it(
    built: Path, tmp_path: Path
) -> None:
    assert _payload(built, "intuition")["empty"]
    dom = _dom(f"file://{built}/intuition.html", tmp_path)
    assert _chapters(dom) == []
    flat = _text(dom)
    assert "so there is no story to tell" in flat and "failed to load" not in flat
    assert "rf-intuition" in flat and "interpretation_record" in flat


def test_intuition_story_leaves_out_what_the_payload_lacks(built: Path, tmp_path: Path) -> None:
    x = _craft_intuition(built)
    x["concepts"] = {"items": [], "total": 0, "omitted": 0, "links_omitted": 0}
    x["queue"], x["reviewed"] = {"items": [], "omitted": 0}, {"items": [], "omitted": 0}
    _rewrite(built, "intuition", x)
    assert _chapters(_dom(f"file://{built}/intuition.html", tmp_path)) == ["ch-readings"]


def test_intuition_story_reduced_motion_shows_everything_at_once(
    built: Path, tmp_path: Path
) -> None:
    _craft_intuition(built)
    dom = _dom(f"file://{built}/intuition.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) == 4
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_intuition_page_clicks_raise_no_script_error(built: Path) -> None:
    _craft_intuition(built)
    result = _drive(built / "intuition.html")
    assert result["done"] and not result["errors"], result["errors"][:5]
