"""The Extracted data and Findings "The story" tabs (chapters, bars, scope, reduced motion) in headless Chromium.

A built hub (the `mined_world` fixture) has its shell, mining and findings payloads rewritten with known numbers;
each story must show numbered chapters whose figures equal those payloads (computed, never typed), follow the scope
bar for per-paper counts and label whole-corpus aggregates, leave out chapters the payload has no data for, keep
every earlier hash link on the earlier views, show everything at once under reduced motion and raise no script
error. Skipped without chromium.
"""

# ruff: noqa: E501, F811  (fixtures)

from __future__ import annotations

import re
import shutil
import string
from pathlib import Path
from typing import Any

import pytest

from factory.services import hub_build as hb
from factory.services import hub_findings as hf
from factory.services.context import Project
from tests.test_hub_build import mined_world, world  # noqa: F401  (fixtures)
from tests.test_hub_findings import fixture_data
from tests.test_hub_payloads_flow import listed_miners  # noqa: F401  (fixture)
from tests.test_hub_ui_chapters_pages import _chapters, _dom, _payload, _rewrite, _text
from tests.test_hub_ui_clicks import _drive

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(shutil.which("chromium") is None, reason="chromium is not on PATH"),
]

PUBLISHED = ["2020-03-01"] * 3 + ["2021-06-01"] * 3
LAYERS = ["core", "core", "benchmark", "core", "benchmark", "unlayered"]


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


def _works(ui: Path) -> list[str]:
    """Give the six shell works known dates and layers; return their ids."""
    shell = _payload(ui, "shell")
    assert len(shell["works"]) == 6
    for w, pub, layer in zip(shell["works"], PUBLISHED, LAYERS, strict=True):
        w.update(published=pub, year=int(pub[:4]), layer=layer)
    _rewrite(ui, "shell", shell)
    return [w["id"] for w in shell["works"]]


def _field(
    miner: str,
    name: str,
    read: int,
    missing: int,
    gap: int,
    missing_idx: list[int] | None = None,
    undetermined_idx: list[int] | None = None,
) -> dict[str, Any]:
    return {
        "missing_idx": [] if missing_idx is None else missing_idx,
        "undetermined_idx": [] if undetermined_idx is None else undetermined_idx,
        "key": f"{miner}.{name}",
        "miner": miner,
        "field": name,
        "required": False,
        "primary": True,
        "read": read,
        "missing": missing,
        "undetermined": gap,
        "unread": 6 - read,
        "share_of_read": missing / read,
        "share_of_included": (missing + 6 - read) / 6,
    }


def _craft_data(ui: Path) -> list[str]:
    ids = _works(ui)
    m = _payload(ui, "mining")

    def miner(name: str, a: list[int], b: list[int]) -> dict[str, Any]:
        return {
            "name": name,
            "version": 1,
            "a": a,
            "b": b,
            "both": 0,
            "only_a": len(a),
            "only_b": 0,
            "unread": 6 - len(set(a) | set(b)),
        }

    m["coverage"] = {
        "works": ids,
        "miners": [
            miner("m-x-a", [0, 1, 2, 3, 4], [0, 1]),
            miner("m-x-b", [0, 1, 2], []),
            miner("m-x-c", [3, 4], [3]),
        ],
        "not_read_by_any": [5],
        "methods": "m",
    }
    m["holes"] = {
        "fields": [
            _field("m-x-a", "kind", 5, 2, 1, [0, 4], [3]),
            _field("m-x-a", "mode", 5, 0, 0),
            _field("m-x-b", "kind", 3, 1, 0, [0]),
            _field("m-x-c", "kind", 2, 0, 2, [], [3, 4]),
        ],
        "works": [
            {
                "id": ids[0],
                "title": "t",
                "published": PUBLISHED[0],
                "missing": ["m-x-a.kind", "m-x-b.kind"],
                "undetermined": ["m-x-c.kind"],
            },
            {
                "id": ids[4],
                "title": "t",
                "published": PUBLISHED[4],
                "missing": ["m-x-a.kind"],
                "undetermined": [],
            },
        ],
        "methods": "m",
    }
    m["grids"] = []
    _rewrite(ui, "mining", m)
    return ids


@pytest.fixture
def data(built: Path) -> tuple[Path, list[str]]:
    return built, _craft_data(built)


def _story(dom: str) -> str:
    return _text(dom[dom.index('id="view"') :])


# ---------------------------------------------------------------- data


def test_data_story_is_the_default_and_old_hash_links_open_the_old_views(
    data: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = data
    dom = _dom(f"file://{ui}/data.html", tmp_path)
    assert 'data-tab="story"' in dom and 'data-tab="details"' in dom
    assert _chapters(dom) and 'id="cov"' not in dom
    for hash_ in (
        "#view=coverage",
        "#view=holes",
        "#view=grid",
        "#miner=m-x-a",
        "#sort=__title|a",
        "#p=1",
    ):
        old = _dom(f"file://{ui}/data.html{hash_}", tmp_path)
        assert not _chapters(old), hash_
        assert "dbar" in old and "Who read what" in old, hash_
    cov = _dom(f"file://{ui}/data.html#view=coverage", tmp_path)
    assert 'id="cov"' in cov
    explicit = _dom(f"file://{ui}/data.html#tab=details", tmp_path)
    assert not _chapters(explicit) and "Who read what" in explicit


def test_data_story_chapters_and_numbers_equal_the_payload(
    data: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = data
    dom = _dom(f"file://{ui}/data.html", tmp_path)
    ids = _chapters(dom)
    assert ids == [
        "ch-miners",
        "ch-twice",
        "ch-columns",
        "ch-gaps",
        "ch-notread",
        "ch-coverage",
        "ch-layers",
        "ch-holes",
    ]
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, len(ids) + 1)]
    assert 'class="ch-nav"' in dom
    flat = _story(dom)
    # 1. papers read of the included papers, per miner
    assert "3 miners read papers" in flat
    for k, of in ((5, 6), (3, 6), (2, 6)):
        assert f"{k} of {of} · {pct(k, of)}" in flat, k
    # 2. checked twice: 2 + 0 + 1 of 5 + 3 + 2
    assert f"3 of 10 of the first readings were checked by a second reading ({pct(3, 10)})" in flat
    assert f"2 of 5 · {pct(2, 5)}" in flat  # m-x-a: two of five first readings checked
    # 3. columns: two of four have no blank; the emptiest is the one with 2 of 5 blank
    assert f"2 of 4 columns have a value for every paper their miner read ({pct(2, 4)})" in flat
    assert f"blank for 2 of 5 of the papers read ({pct(2, 5)})" in flat
    assert f"1 of 3 · {pct(1, 3)}" in flat
    # 4. gaps
    assert "2 of 4 columns hold answers such as" in flat
    assert f"2 of 2 · {pct(2, 2)}" in flat and f"1 of 5 · {pct(1, 5)}" in flat
    # 5. not read: one paper no miner read
    assert f"1 of 6 papers have been read by no miner ({pct(1, 6)})" in flat
    # 6. coverage: five papers read by two miners, one by none
    assert f"read by 2 of the 3 miners: 5 of 6 papers ({pct(5, 6)})" in flat
    assert "Read by 0 miners" in flat and "Read by 2 miners" in flat
    # 7. layers: core 3 of 3, benchmark 2 of 2, unlayered 0 of 1
    assert f"5 of 6 papers were read by at least one miner ({pct(5, 6)}), across 3 layers" in flat
    assert f"3 of 3 · {pct(3, 3)}" in flat and f"0 of 1 · {pct(0, 1)}" in flat
    # 8. the holes: the worst paper has three fields empty or undetermined
    assert (
        "2 papers in scope miss several coded fields" in flat
        and "3 fields empty or undetermined" in flat
    )
    assert "scope-label" not in dom  # no scope, no label


def test_data_story_follows_the_scope_bar_and_labels_the_whole_corpus_counts(
    data: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = data
    dom = _dom(f"file://{ui}/data.html#scope.from=2021-01", tmp_path)
    ids = _chapters(dom)
    flat = _story(dom)
    # papers 3 to 5 are in scope: m-x-a read two of them, m-x-b none (left out), m-x-c two
    assert "2 miners read papers" in flat
    assert f"2 of 3 · {pct(2, 3)}" in flat and "5 of 6" not in flat
    assert f"1 of 4 of the first readings were checked by a second reading ({pct(1, 4)})" in flat
    assert f"1 of 3 papers have been read by no miner ({pct(1, 3)})" in flat
    assert (
        "2 papers in scope miss" not in flat
        and "1 paper in scope miss several coded fields" in flat
    )
    assert "1 field empty or undetermined" in flat
    # the per-column counts list their papers, so they are recomputed over the scope (no whole-corpus label)
    assert "These counts cover every included paper the miner read" not in flat
    assert f"2 of 3 columns have a value for every paper their miner read ({pct(2, 3)})" in flat
    assert f"blank for 1 of 2 of the papers read ({pct(1, 2)})" in flat
    assert "2 of 3 columns hold answers such as" in flat
    assert f"2 of 2 · {pct(2, 2)}" in flat
    assert ids == [
        "ch-miners",
        "ch-twice",
        "ch-columns",
        "ch-gaps",
        "ch-notread",
        "ch-coverage",
        "ch-layers",
        "ch-holes",
    ]
    # the scoped story is not the whole one
    assert flat != _story(_dom(f"file://{ui}/data.html", tmp_path))


def test_data_story_empty_scope_names_itself_and_drops_the_recomputable_chapters(
    data: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = data
    dom = _dom(f"file://{ui}/data.html#scope.from=2999-01", tmp_path)
    assert "No paper falls in this scope" in _story(dom) and "data-scope-reset" in dom
    assert _chapters(dom) == []  # every column lists its papers, so none keeps a whole-corpus count


def test_data_story_keeps_whole_corpus_columns_for_a_payload_without_paper_lists(
    data: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = data
    m = _payload(ui, "mining")
    for f in m["holes"]["fields"]:
        del f["missing_idx"], f["undetermined_idx"]
    _rewrite(ui, "mining", m)
    dom = _dom(f"file://{ui}/data.html#scope.from=2999-01", tmp_path)
    assert _chapters(dom) == ["ch-columns", "ch-gaps"]
    assert "scope-label" in dom


def test_data_story_leaves_out_what_the_payload_lacks(
    data: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = data
    m = _payload(ui, "mining")
    m["holes"]["works"] = []
    m["holes"]["fields"] = [
        f for f in m["holes"]["fields"] if f["missing"] == 0 and f["undetermined"] == 0
    ]
    for mi in m["coverage"]["miners"]:
        mi["b"] = []
    _rewrite(ui, "mining", m)
    ids = _chapters(_dom(f"file://{ui}/data.html", tmp_path))
    assert ids == ["ch-miners", "ch-columns", "ch-notread", "ch-coverage", "ch-layers"], ids
    # a neutral project: no miner has read anything
    m["coverage"] = {"works": [], "miners": [], "not_read_by_any": [], "methods": "m"}
    m["holes"] = {"fields": [], "works": [], "methods": "m"}
    _rewrite(ui, "mining", m)
    dom = _dom(f"file://{ui}/data.html", tmp_path)
    assert _chapters(dom) == []
    assert "No extraction is recorded yet" in _text(dom) and "failed to load" not in dom


def test_data_story_reduced_motion_shows_everything_at_once(
    data: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = data
    dom = _dom(f"file://{ui}/data.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) >= 6
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_data_page_clicks_raise_no_script_error(data: tuple[Path, list[str]]) -> None:
    ui, _ids = data
    result = _drive(ui / "data.html")
    assert result["done"] and not result["errors"], result["errors"][:5]


# ---------------------------------------------------------------- findings


def _craft_findings(ui: Path) -> list[str]:
    ids = _works(ui)
    f = _payload(ui, "findings")
    # the built world has none of the pilot's miners, so its payload has no cards and no stage
    # wording (a card is left out when its miner is not registered): start from a pilot-shaped one
    base = hf.findings_from(fixture_data())
    cards = {c["rule"]: c for c in base["cards"]}
    f["methods"] = {**f["methods"], "cycle": base["methods"]["cycle"]}

    def make(rule: str, **kw: Any) -> None:
        c = cards[rule]
        names = [n for _, n, _, _ in string.Formatter().parse(c["template"]) if n]
        kw["params"] = {n: "x" for n in names} | kw["params"]
        c.update(
            available=True, population={"with_value": 5, "of_included": 6, "complete": False}, **kw
        )
        c["say"] = c["template"].format(**c["params"])

    make(
        "no_human",
        numerator=3,
        denominator=5,
        ids=[ids[0], ids[1], ids[3]],
        rest_ids=[ids[2], ids[4]],
        params={"share_cap": "Three in five"},
        evidence=[{"work": ids[i], "quote": f"quote {i}"} for i in (0, 1, 3)],
        distribution=[
            {"value": "none", "n": 3, "hit": True},
            {"value": "some", "n": 2, "hit": False},
        ],
    )
    make(
        "least_automated_stage",
        numerator=1,
        denominator=4,
        ids=[ids[2]],
        rest_ids=[ids[3], ids[4], ids[5]],
        params={"stage": "alpha", "share_cap": "A quarter", "share": "a quarter"},
        evidence=[{"work": ids[2], "quote": "quote 2"}],
        extra={"stage": "a", "most_automated": {"stage": "b", "n": 3}},
    )
    make(
        "data_release",
        numerator=2,
        denominator=3,
        ids=[ids[0], ids[5]],
        rest_ids=[ids[1]],
        params={"share_cap": "Two in three", "share": "two in three", "code_cap": "x", "code": "x"},
        evidence=[{"work": ids[0], "quote": "quote 0"}, {"work": ids[5], "quote": "quote 5"}],
        extra={"code_released": {"n": 1}},
    )
    made = {"no_human", "least_automated_stage", "data_release"}
    off = {
        "available": False,
        "say": None,
        "numerator": 0,
        "denominator": 0,
        "share": None,
        "ids": [],
        "rest_ids": None,
        "evidence": [],
        "extra": {},
        "distribution": [],
        "params": {},
    }
    f["cards"] = [c if c["rule"] in made else {**c, **off} for c in cards.values()]

    def stage(key: str, label: str, auto: list[str], of: int) -> dict[str, Any]:
        return {
            "stage": key,
            "label": label,
            "automated": len(auto),
            "of": of,
            "share": len(auto) / of,
            "ids": auto,
            "quotes": {},
            "techniques_listed": 0,
            "techniques_used": 0,
            "techniques": [],
            "not_stated": 0,
            "other": 0,
            "unlisted": 0,
            "core": 0,
        }

    f["cycle"] = {
        "stages": [
            stage("a", "Alpha stage", [ids[2]], 4),
            stage("b", "Beta stage", [ids[3], ids[4], ids[5]], 4),
        ],
        "of": 4,
        "of_ids": [ids[2], ids[3], ids[4], ids[5]],
        "core": 0,
        "population": {},
        "methods": "m",
        "vocab": base["cycle"]["vocab"],
    }

    def bar(segs: list[tuple[str, str, list[str]]]) -> dict[str, Any]:
        return {
            "n": sum(len(i) for _, _, i in segs),
            "segments": [{"key": k, "label": lab, "n": len(i), "ids": i} for k, lab, i in segs],
        }

    data_bar = bar([("released", "Released", [ids[0], ids[5]]), ("no", "Not released", [ids[1]])])
    code_bar = bar([("released", "Released", [ids[0]]), ("no", "Not released", [ids[1]])])
    f["openness"] = {
        "groups": [
            {"key": "all", "label": "All papers", "n": 3, "data": data_bar, "code": code_bar}
        ],
        "n": 3,
        "population": {},
        "methods": "m",
    }
    f["claims"] = {
        "n": 3,
        "columns": [
            {"key": "sim", "label": "Simulation"},
            {"key": "real", "label": "Real experiment"},
        ],
        "rows": [
            {
                "key": "tool",
                "label": "A tool",
                "n": 3,
                "cells": {
                    "sim": {"n": 2, "ids": [ids[0], ids[3]]},
                    "real": {"n": 1, "ids": [ids[4]]},
                },
            }
        ],
        "column_totals": {"sim": 2, "real": 1},
        "population": {},
        "methods": "m",
    }
    _rewrite(ui, "findings", f)
    return ids


@pytest.fixture
def findings(built: Path) -> tuple[Path, list[str]]:
    return built, _craft_findings(built)


def test_findings_story_is_the_default_and_old_hash_links_open_the_old_page(
    findings: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = findings
    dom = _dom(f"file://{ui}/findings.html", tmp_path)
    assert 'data-tab="story"' in dom and 'data-tab="details"' in dom and _chapters(dom)
    assert 'class="fgrid"' not in dom
    for hash_ in ("#f=no_human", "#f=no_human&v=evidence", "#stage=a", "#tab=details"):
        old = _dom(f"file://{ui}/findings.html{hash_}", tmp_path)
        assert not _chapters(old) and 'id="fg"' in old, hash_
    assert 'class="lp"' in _dom(f"file://{ui}/findings.html#f=no_human", tmp_path)


def test_findings_story_has_a_chapter_per_card_and_numbers_equal_the_payload(
    findings: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = findings
    dom = _dom(f"file://{ui}/findings.html", tmp_path)
    ids = _chapters(dom)
    assert ids == [
        "ch-card-no-human",
        "ch-card-least-automated-stage",
        "ch-card-data-release",
        "ch-cycle",
        "ch-openness",
        "ch-claims",
    ]
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, len(ids) + 1)]
    flat = _text(dom[dom.index('id="fstory"') :])
    # a card's lead is computed from its numerator and denominator
    assert (
        f"3 of 5 papers ({pct(3, 5)}) count towards this finding: Three in five of the systems run with no human in the loop"
        in flat
    )
    assert f"1 of 4 papers ({pct(1, 4)}) count towards this finding" in flat
    assert f"2 of 3 papers ({pct(2, 3)}) count towards this finding" in flat
    # its distribution as bars from zero, and its evidence count
    assert f"3 of 5 · {pct(3, 5)}" in flat and f"2 of 5 · {pct(2, 5)}" in flat
    assert (
        "Backed by 3 quotations from 3 papers" in flat
        and "Backed by 1 quotation from 1 paper" in flat
    )
    assert "3 quotations" in flat
    # the stage, openness and claims chapters
    assert "3 of 4 papers (75%) automate beta stage, the most of any stage" in flat
    assert f"1 of 4 · {pct(1, 4)}" in flat and f"3 of 4 · {pct(3, 4)}" in flat
    assert "3 papers have a release record; 2 of 3 say something about code (67%)" in flat
    assert "Not released" in flat
    assert (
        "3 papers have both a claim and a validation level; the most common claim is a tool (3 of 3 papers (100%))"
        in flat
    )
    assert f"2 of 3 · {pct(2, 3)}" in flat and "Simulation" in flat and "Real experiment" in flat
    assert "scope-label" not in dom


def test_findings_story_recomputes_shares_over_the_scope_and_labels_the_distributions(
    findings: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = findings
    dom = _dom(f"file://{ui}/findings.html#scope.from=2021-01", tmp_path)
    flat = _text(dom[dom.index('id="fstory"') :])
    # papers 3 to 5 are in scope: every card lists its denominator's papers, so its share is recomputed
    assert f"1 of 2 papers ({pct(1, 2)}) in scope count towards this finding" in flat  # no_human
    assert (
        f"1 of 1 papers ({pct(1, 1)}) in scope count towards this finding" in flat
    )  # data release
    assert (
        f"0 of 3 papers ({pct(0, 3)}) in scope count towards this finding" in flat
    )  # least automated
    assert "Over the whole corpus" not in flat
    assert "Backed by 1 quotation from 1 paper in scope" in flat
    assert f"3 of 3 papers ({pct(3, 3)}) automate beta stage, the most of any stage" in flat
    assert "1 papers in scope" not in flat
    assert "2 papers in scope have both a claim and a validation level" in flat
    # the distribution has no per-work rows for the denominator: whole corpus, labelled
    assert (
        f"3 of 5 · {pct(3, 5)}" in flat and "scope-label" in dom
    )  # the value distribution stays whole
    assert "The distribution counts every included paper" in flat
    whole = _text(_dom(f"file://{ui}/findings.html", tmp_path))
    assert whole != _text(dom)


def test_findings_story_empty_scope_names_itself(
    findings: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = findings
    dom = _dom(f"file://{ui}/findings.html#scope.from=2999-01", tmp_path)
    assert "No paper falls in this scope" in _text(dom) and "data-scope-reset" in dom
    assert not _chapters(dom)


def test_findings_story_neutral_payload_drops_every_chapter(
    findings: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = findings
    f = _payload(ui, "findings")
    f["cards"] = [{**c, "available": False} for c in f["cards"]]
    f["cycle"] = {**f["cycle"], "stages": []}
    f["openness"] = {**f["openness"], "groups": [], "n": 0}
    f["claims"] = {**f["claims"], "rows": [], "n": 0}
    _rewrite(ui, "findings", f)
    dom = _dom(f"file://{ui}/findings.html", tmp_path)
    assert _chapters(dom) == []
    assert "Findings appear here once papers have been coded" in _text(dom)


def test_findings_story_reduced_motion_shows_everything_at_once(
    findings: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = findings
    dom = _dom(f"file://{ui}/findings.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) >= 5
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_findings_page_clicks_raise_no_script_error(findings: tuple[Path, list[str]]) -> None:
    ui, _ids = findings
    result = _drive(ui / "findings.html")
    assert result["done"] and not result["errors"], result["errors"][:5]


def test_findings_story_keeps_the_whole_corpus_label_for_a_card_without_paper_lists(
    findings: tuple[Path, list[str]], tmp_path: Path
) -> None:
    ui, _ids = findings
    f = _payload(ui, "findings")
    for c in f["cards"]:
        c.pop("rest_ids", None)
    f["cycle"].pop("of_ids")
    _rewrite(ui, "findings", f)
    flat = _text(
        _dom(f"file://{ui}/findings.html#scope.from=2021-01", tmp_path).split('id="fstory"', 1)[1]
    )
    assert f"1 of 3 of the papers behind this finding are in scope ({pct(1, 3)})" in flat
    assert "Over the whole corpus: 3 of 5 papers (60%)" in flat
    assert "3 papers in scope automate beta stage, the most of any stage" in flat
