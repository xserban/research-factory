"""The Protocol and Method "Story" tabs (chapters, numbers, old hash links, reduced motion) in headless Chromium.

A built hub (the `mined_world` fixture) has its protocol and method payloads rewritten with known numbers; the
story view must show numbered chapters whose figures equal those payloads (computed, never typed), keep the old
views behind their tabs and hash links, leave out chapters the payload has no data for, show everything at once
under reduced motion and raise no script error. Skipped without chromium.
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

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def ulid_at(ms: int) -> str:
    """A 26-character ULID whose time part is `ms` milliseconds since the epoch."""
    head = ""
    for _ in range(10):
        head = CROCKFORD[ms % 32] + head
        ms //= 32
    return head + "0" * 16


# 2026-11-23, 2026-11-24 and 2026-11-28 at noon UTC
DATES = {"2026-11-23": 1795435200000, "2026-11-24": 1795521600000, "2026-11-28": 1795867200000}


def pct(n: int, of: int) -> str:
    p = int(100 * n / of + 0.5)
    return "<1%" if p == 0 and n > 0 else f"{p}%"


@pytest.fixture
def built(mined_world: Project, tmp_path: Path) -> Path:
    ui = tmp_path / "ui"
    report = hb.build_static(mined_world, ui)
    assert not report.errors, report.errors
    return ui


def _story_ids(dom: str, marker: str) -> list[str]:
    return _chapters(dom[dom.index(marker) :])


# ---------------------------------------------------------------- protocol


def _craft_protocol(ui: Path) -> dict[str, Any]:
    p: dict[str, Any] = _payload(ui, "protocol")
    crit: list[dict[str, Any]] = [
        {
            "id": "IN01",
            "statement": "The paper reports results on chest CT.",
            "applies_at": "either",
            "parent": "",
            "examples": {},
            "note": "",
            "priority": None,
            "rule": "r",
        },
        {
            "id": "EX01",
            "statement": "Not a thoracic study.",
            "applies_at": "either",
            "parent": "",
            "examples": {},
            "note": "",
            "priority": None,
            "rule": "r",
        },
        {
            "id": "EX02",
            "statement": "No quantitative evaluation.",
            "applies_at": "either",
            "parent": "",
            "examples": {},
            "note": "",
            "priority": None,
            "rule": "r",
        },
        {
            "id": "EX03",
            "statement": "Not in English.",
            "applies_at": "either",
            "parent": "",
            "examples": {},
            "note": "",
            "priority": None,
            "rule": "r",
        },
    ]
    miner = {
        "audit_fraction": 0.02,
        "audit_minimum": 10,
        "dual_extract_sample": 0.1,
        "imports": "deny",
        "version": 1,
    }
    p["protocol"] = {
        "protocol_id": "P@c",
        "status": "ready",
        "press": "confirmed",
        "amendments": [],
        "spec": {
            "criteria": crit,
            "miners": [
                {**miner, "name": "m-one", "evidence": True, "exploratory": False},
                {**miner, "name": "m-two", "evidence": False, "exploratory": True},
                {**miner, "name": "m-three", "evidence": False, "exploratory": True},
            ],
            "sources": [],
            "queries": [],
            "limits": [],
        },
    }
    p["question"] = {
        "question_id": "Q@1",
        "raw_goal": "Which model is best for chest CT reports?",
        "spec": {
            "primary_question": "Which vision-language model reports best on chest CT?",
            "objectives": "Rank the models.",
            "sub_questions": [
                {"id": "SQ1", "text": "Which tasks are covered?", "serves": ""},
                {"id": "SQ2", "text": "Which metrics?", "serves": ""},
                {"id": "SQ3", "text": "Which data?", "serves": ""},
            ],
            "non_goals": [
                {"id": "NG01", "text": "Chest X-ray is out."},
                {"id": "NG02", "text": "Position papers are out."},
            ],
            "slots": [],
        },
    }
    fp = {"criteria": "a", "screening": "b"}

    def ver(
        pid: str,
        amd: str | None,
        changed: list[str],
        semantic: bool,
        reason: str,
        day: str | None = None,
    ) -> dict[str, Any]:
        return {
            "protocol_id": pid,
            "kind": "initial" if amd is None else "amendment",
            "amendment_id": amd,
            "reason": reason,
            "semantic": semantic,
            "changes": [],
            "other_changes": [],
            "fingerprints": fp,
            "changed": changed,
            "diff": {k: {"before": None, "after": None, "items": []} for k in changed},
            "recorded_at": (day or "2026-11-20") + "T09:30:00Z",
            "recorded_by": "alice" if amd is None else "bob",
            "recorded_by_kind": "human",
        }

    p["versions"] = [
        ver("P@v0", None, [], True, ""),
        ver(
            "P@v1",
            "amd_" + ulid_at(DATES["2026-11-23"]),
            ["criteria", "screening"],
            True,
            "Sensitivity was too low, so IN01 was loosened.",
            "2026-11-23",
        ),
        ver(
            "P@v2",
            "amd_" + ulid_at(DATES["2026-11-24"]),
            ["rationale"],
            False,
            "Wording of the rationale.",
            "2026-11-24",
        ),
        ver(
            "P@v3",
            "amd_" + ulid_at(DATES["2026-11-28"]),
            ["criteria", "miners"],
            True,
            "Added the miner list.",
            "2026-11-28",
        ),
    ]
    p["deviations"] = [
        {
            "deviation_id": "dev_1",
            "protocol_id": "P@v3",
            "description": "Backward round one retrieves a subset.",
            "reason": "Usage budget.",
            "affects": ["fulltext", "screening:full-text"],
        },
        {
            "deviation_id": "dev_2",
            "protocol_id": "P@v3",
            "description": "One source was skipped.",
            "reason": "Offline.",
            "affects": ["fulltext"],
        },
    ]
    p["criteria_excluded"] = {
        "EX01": {"title-abstract": 30, "full-text": 5},
        "EX02": {"title-abstract": 10},
    }

    def finding(sev: str) -> dict[str, str]:
        return {"element": "x", "finding": "f", "severity": sev}

    p["press"] = [
        {
            "review_id": "prs_1",
            "protocol_id": "P@v0",
            "confirmed": True,
            "event_id": "e1",
            "findings": [finding("major"), finding("minor"), finding("minor")],
            "responses": [{}, {}, {}],
        },
        {
            "review_id": "prs_2",
            "protocol_id": "P@v1",
            "confirmed": False,
            "event_id": "e2",
            "findings": [finding("minor")],
            "responses": [],
        },
    ]
    _rewrite(ui, "protocol", p)
    return p


@pytest.fixture
def proto(built: Path) -> tuple[Path, dict[str, Any]]:
    return built, _craft_protocol(built)


def test_protocol_story_is_the_default_and_old_hash_links_open_the_old_views(
    proto: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = proto
    dom = _dom(f"file://{ui}/protocol.html", tmp_path)
    assert 'data-tab="story"' in dom and 'data-tab="versions"' in dom
    assert _chapters(dom)
    for old, needle in (
        ("#tab=versions", "Version history"),
        ("#tab=decisions", "Decision map"),
        ("#sec=criteria", "Criteria"),  # no tab: the Plan opens, as before
        ("#ver=1", "Decisions behind this section"),
        ("#dec=dec_x", "Decisions behind this section"),
    ):
        page = _dom(f"file://{ui}/protocol.html{old}", tmp_path)
        assert not _chapters(page), old
        assert needle in _text(page), old


def test_protocol_story_chapters_and_numbers_equal_the_payload(
    proto: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = proto
    dom = _dom(f"file://{ui}/protocol.html", tmp_path)
    ids = _chapters(dom)
    assert ids == [
        "ch-question",
        "ch-versions",
        "ch-deviations",
        "ch-criteria",
        "ch-miners",
        "ch-review",
    ]
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, len(ids) + 1)]
    assert 'class="ch-nav"' in dom
    flat = _text(dom)
    # the question as recorded
    assert "Which vision-language model reports best on chest CT?" in flat
    assert "3 sub-questions" in flat and "2 exclusions" in flat and "Chest X-ray is out." in flat
    # versions: one registered plan and three amendments, two changing the plan, one wording only
    assert (
        "4 versions are recorded: the registered plan and 3 amendments, 2 that change the plan and 1 that only reword it."
        in flat
    )
    for d in ("2026-11-20", "2026-11-23", "2026-11-24", "2026-11-28"):
        assert d in flat, d
    assert "registered 2026-11-20 by alice" in flat and "2026-11-24 by bob" in flat
    assert "Sensitivity was too low, so IN01 was loosened." in flat
    assert "changes the plan" in flat and "wording only" in flat
    assert (
        f"2 of 3 · {pct(2, 3)}" in flat and f"1 of 3 · {pct(1, 3)}" in flat
    )  # criteria changed in 2 of 3 amendments
    # deviations
    assert "2 departures from the registered protocol are declared." in flat
    assert "Backward round one retrieves a subset." in flat and "2 of 2 · 100%" in flat
    # criteria: three exclusion criteria, two used; EX01 cited most (30 + 5)
    assert "2 of 3 exclusion criteria excluded at least one work; EX01 was cited most (35)." in flat
    assert "40 at title and abstract · 5 at full text" in flat
    assert re.search(r"EX03[^<]*0", flat)  # a criterion never used keeps its row
    # miners: one evidence, two exploratory
    assert "3 miners are declared in the protocol: 1 for evidence and 2 exploratory." in flat
    assert "m-one" in flat and "2%" in flat
    # PRESS: two reviews, four findings, one confirmed
    assert (
        "2 PRESS reviews raised 4 findings; 1 of 2 reviews are confirmed." in flat
        or "2 PRESS reviews raised 4 findings; 1 of 2 review is confirmed." in flat
    )
    assert f"3 of 4 · {pct(3, 4)}" in flat and f"1 of 4 · {pct(1, 4)}" in flat


def test_protocol_story_leaves_out_what_the_payload_lacks(
    proto: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, p = proto
    p["question"] = {"question_id": "Q@1", "raw_goal": "", "spec": None}
    p["versions"], p["deviations"], p["press"], p["criteria_excluded"] = [], [], [], {}
    p["protocol"]["spec"]["miners"] = []
    _rewrite(ui, "protocol", p)
    dom = _dom(f"file://{ui}/protocol.html", tmp_path)
    assert _chapters(dom) == []
    flat = _text(dom)
    assert "so there is no story to tell" in flat and "failed to load" not in flat
    # one chapter alone: a single version and no amendment
    p["versions"] = [p_v for p_v in _craft_protocol(ui)["versions"][:1]]
    _rewrite(
        ui,
        "protocol",
        p
        | {
            "question": {"question_id": "Q", "raw_goal": "", "spec": None},
            "deviations": [],
            "press": [],
            "criteria_excluded": {},
        },
    )
    dom = _dom(f"file://{ui}/protocol.html", tmp_path)
    assert _chapters(dom) == ["ch-versions", "ch-miners"] or _chapters(dom) == ["ch-versions"]
    assert "One version is recorded and no amendment has been made." in _text(dom)


def test_protocol_story_reduced_motion_shows_everything_at_once(
    proto: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = proto
    dom = _dom(f"file://{ui}/protocol.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) >= 5
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_protocol_page_clicks_raise_no_script_error(proto: tuple[Path, dict[str, Any]]) -> None:
    ui, _p = proto
    result = _drive(ui / "protocol.html")
    assert result["done"] and not result["errors"], result["errors"][:5]


# ---------------------------------------------------------------- method

STAGE_IDS = [
    "literature-review",
    "ideation-hypothesis",
    "experiment-design",
    "implementation-execution",
    "lab-automation",
    "data-analysis",
    "paper-writing",
    "review-verification",
    "other",
]


def _craft_method(ui: Path) -> dict[str, Any]:
    m: dict[str, Any] = _payload(ui, "method")
    lc = m["lifecycle"]
    names = {s["id"]: s["name"] for s in lc["stages"]}
    assert list(names) == STAGE_IDS or set(names) == set(STAGE_IDS)
    covered = {
        "literature-review": (6, 4, 2),
        "data-analysis": (4, 1, 3),
        "paper-writing": (2, 2, 0),
    }
    lc["works"] = [
        {
            "id": f"rf:w{i}",
            "slug": f"w{i}",
            "title": f"Paper {i}",
            "year": "2026",
            "layer": "core" if i < 6 else "benchmark",
            "stages": {},
        }
        for i in range(10)
    ]
    lc["layers"] = [{"id": "core", "n": 6}, {"id": "benchmark", "n": 4}]
    lc["matrix"] = [
        {
            "stage": s,
            "n": covered.get(s, (0, 0, 0))[0],
            "layers": {
                "core": covered.get(s, (0, 0, 0))[1],
                "benchmark": covered.get(s, (0, 0, 0))[2],
            },
        }
        for s in names
    ]
    lc["modes"] = ["automated", "human-assisted", "mentioned-only"]
    lc["stage_mode"] = [
        {
            "stage": s,
            "modes": {
                "automated": 3 if s == "data-analysis" else 0,
                "human-assisted": 1 if s == "literature-review" else 0,
                "mentioned-only": 2 if s == "paper-writing" else 0,
            },
        }
        for s in names
    ]
    lc["distinct_stages"] = [{"k": 1, "n": 3}, {"k": 2, "n": 5}, {"k": 3, "n": 2}]
    sq = lc["sequences"]
    sq.update(
        n_papers=10,
        n_rows=24,
        entry={
            s: (7 if s == "literature-review" else 3 if s == "data-analysis" else 0) for s in names
        },
        exit={s: (10 if s == "paper-writing" else 0) for s in names},
        orders=[
            {"path": ["literature-review", "data-analysis", "paper-writing"], "n": 6},
            {"path": ["data-analysis", "paper-writing"], "n": 4},
        ],
        loops=[{"from": "data-analysis", "to": "literature-review", "n": 2, "times": 3}],
    )
    m["steps"].update(
        n_rows=12,
        n_works=5,
        stages=[
            {
                "id": s,
                "name": names[s],
                "n_steps": {"literature-review": 8, "data-analysis": 4}.get(s, 0),
                "n_works": 2,
                "works": [],
            }
            for s in names
        ],
    )
    m["taxonomy"]["registered"] = [
        {
            "name": "t-layers",
            "latest": 2,
            "open_proposals": 1,
            "versions": [
                {
                    "version": 2,
                    "date": "2026-11-20",
                    "n_dimensions": 2,
                    "n_categories": 9,
                    "digest": "d",
                    "rationale": "",
                    "miner": None,
                    "against": 1,
                    "diff": [],
                    "dimensions": [],
                },
                {
                    "version": 1,
                    "date": "2026-11-10",
                    "n_dimensions": 1,
                    "n_categories": 5,
                    "digest": "c",
                    "rationale": "",
                    "miner": None,
                    "against": None,
                    "diff": None,
                    "dimensions": [],
                },
            ],
        }
    ]
    _rewrite(ui, "method", m)
    return m


def _craft_review(ui: Path) -> None:
    """The payloads the review story reads, rewritten with known numbers."""
    so: dict[str, Any] = _payload(ui, "sources")
    so["search"]["identification"] = {
        "databases": {"arxiv": 700, "pubmed": 300},
        "other": {"citation-chase": 100, "hand-search": 0},
        "duplicates_removed": 50,
    }
    so["acquisition"]["not_retrieved"] = 12
    _rewrite(ui, "sources", so)
    pl: dict[str, Any] = _payload(ui, "pipeline")
    pl["stations"] = [
        {"key": "search", "label": "Search", "n": 1100, "of": None, "sub": "records found"},
        {"key": "screen", "label": "Screen", "n": 900, "of": 1100, "sub": "records screened"},
        {"key": "fulltext", "label": "Full text", "n": 80, "of": 100, "sub": "full texts assessed"},
        {"key": "convert", "label": "Convert", "n": 70, "of": 100, "sub": "texts converted"},
        {"key": "synthesize", "label": "Synthesise", "n": 3, "of": None, "sub": "pages recorded"},
        {"key": "report", "label": "Write up", "n": 0, "of": None, "sub": "drafts released"},
    ]
    _rewrite(ui, "pipeline", pl)
    pr: dict[str, Any] = _payload(ui, "protocol")
    pr["criteria_excluded"] = {
        "EX01": {"title-abstract": 30, "full-text": 10},
        "EX02": {"title-abstract": 20},
    }
    spec = pr["protocol"]["spec"]
    spec["criteria"] = [{"id": i, "rule": f"Rule {i}"} for i in ("IN01", "EX01", "EX02")]
    spec["screening"] = {"audit_fraction": 0.02, "audit_minimum": 10}
    spec["miners"] = [
        {"name": "m-one", "audit_fraction": 0.02},
        {"name": "m-two", "audit_fraction": 0.05},
    ]
    _rewrite(ui, "protocol", pr)
    sc: dict[str, Any] = _payload(ui, "screening")
    sc["panel"]["calibration"] = {
        "drawn": 6,
        "labelled": 5,
        "passed": {"A": True, "B": False},
        "required": True,
    }
    sc["two_screeners"] = [
        {"stage": "title-abstract", "phase": "screening", "n": 100, "agree": 90, "kappa": 0.8},
        {"stage": "full-text", "phase": "screening", "n": 50, "agree": 40, "kappa": None},
        {"stage": "full-text", "phase": "calibration", "n": 3, "agree": 3, "kappa": None},
    ]
    _rewrite(ui, "screening", sc)
    mi: dict[str, Any] = _payload(ui, "mining")
    mi["miners"]["miners"] = [
        {
            "name": "m-one",
            "listed": True,
            "status": {"rows": 100},
            "use": {"evidence": True, "exploratory": False},
            "agreement": {"fairer": {"overall": {"agreed": 80, "total": 100}}},
        },
        {
            "name": "m-two",
            "listed": True,
            "status": {"rows": 40},
            "use": {"evidence": False, "exploratory": True},
            "agreement": {"fairer": {"overall": {"agreed": 0, "total": 0}}},
        },
        {
            "name": "m-three",
            "listed": True,
            "status": {"rows": 10},
            "use": {"evidence": False, "exploratory": True},
            "agreement": {},
        },
    ]
    _rewrite(ui, "mining", mi)


@pytest.fixture
def meth(built: Path) -> tuple[Path, dict[str, Any]]:
    _craft_review(built)
    return built, _craft_method(built)


def test_method_story_is_the_default_and_old_hash_links_open_the_old_views(
    meth: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _m = meth
    dom = _dom(f"file://{ui}/method.html", tmp_path)
    assert (
        'data-tab="story"' in dom and 'data-tab="lifecycle"' in dom and 'data-tab="studied"' in dom
    )
    assert _chapters(dom)
    for old, needle in (
        ("#tab=lifecycle", "Stage coverage"),
        ("#tab=steps", "Exploratory"),
        ("#tab=taxonomy", "Taxonomies"),
        ("#stage=data-analysis", "Stage coverage"),  # no tab: the Lifecycle opens, as before
        ("#layer=core", "Stage coverage"),
    ):
        page = _dom(f"file://{ui}/method.html{old}", tmp_path)
        assert not _chapters(page), old
        assert needle in _text(page), old


def test_method_story_is_the_reviews_own_method_and_numbers_equal_the_payloads(
    meth: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _m = meth
    dom = _dom(f"file://{ui}/method.html", tmp_path)
    assert _chapters(dom) == [
        "ch-search",
        "ch-screening",
        "ch-fulltext",
        "ch-mining",
        "ch-agreement",
        "ch-checks",
        "ch-written",
        "ch-taxonomy",
    ]
    flat = _text(dom)
    assert (
        "1,100 records were identified: 1,000 from 2 databases and 100 from other routes; 50 duplicates were removed."
        in flat
    )
    assert (
        "900 of 1,100 records screened (82%); the protocol sets 3 criteria; 60 exclusions are recorded under 2 criteria; EX01 is cited most often (40 of 60 (67%))."
        in flat
    )
    assert (
        "80 of 100 full texts assessed (80%); 70 of 100 texts converted (70%); 12 full texts could not be retrieved."
        in flat
    )
    assert (
        "3 miners read the included papers and record 150 rows; 1 is an evidence miner and 2 are exploratory."
        in flat
    )
    assert (
        "two screeners agree on 130 of 150 screening decisions (87%); 1 miner has a second reading, agreeing on 80 of 100 field values (80%)."
        in flat
    )
    assert (
        "screening audits sample 2% of decisions, at least 10 records; 5 of 6 calibration records labelled (83%); 1 of 2 calibration passes passed (50%)."
        in flat
    )
    assert "3 pages recorded." in flat
    assert "1 taxonomy is registered, in 2 versions." in flat
    # the studied topic is not named: no stage, layer or lifecycle word of the old story
    assert "Literature review" not in flat and "paper-and-stage" not in flat


def test_studied_lifecycle_story_chapters_and_numbers_equal_the_payload(
    meth: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _m = meth
    dom = _dom(f"file://{ui}/method.html#tab=studied", tmp_path)
    ids = _chapters(dom)
    assert ids == [
        "ch-stages",
        "ch-layers",
        "ch-modes",
        "ch-breadth",
        "ch-order",
        "ch-steps",
    ]
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, len(ids) + 1)]
    flat = _text(dom)
    # stages: ten papers, three of nine stages covered, literature review most often
    assert (
        "10 papers are placed in the stages; 3 of 9 stages are covered by at least one, most often Literature review (6 of 10 (60%))."
        in flat
    )
    assert (
        f"6 of 10 · {pct(6, 10)}" in flat
        and f"4 of 10 · {pct(4, 10)}" in flat
        and f"2 of 10 · {pct(2, 10)}" in flat
    )
    # layers
    assert "The papers fall in 2 layers;" in flat and "(6 of 10 (60%))" in flat
    # modes: 3 automated + 1 human-assisted + 2 mentioned only
    assert (
        "6 paper-and-stage pairs are coded by mode; automated is the most common (3 of 6 (50%))."
        in flat
    )
    assert (
        "6 paper-and-stage pairs are coded by mode" in flat
        and f"3 of 6 · {pct(3, 6)}" in flat
        and f"2 of 6 · {pct(2, 6)}" in flat
        and f"1 of 6 · {pct(1, 6)}" in flat
    )
    # breadth
    assert "Most papers cover 2 stages (5 of 10 (50%)); the widest covers 3." in flat
    # order
    assert (
        "10 papers have an ordered sequence (24 stage rows)" in flat
        and "the commonest start is Literature review (7 of 10 (70%))" in flat
    )
    assert "2 loops back are recorded." in flat
    assert f"6 of 10 · {pct(6, 10)}" in flat
    # steps
    assert (
        "12 steps are read from 5 papers; Literature review has the most (8 of 12 (67%))." in flat
    )
    assert "Exploratory" in flat


def test_lifecycle_tabs_are_hidden_when_the_lifecycle_payload_is_empty(
    meth: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, m = meth
    lc = m["lifecycle"]
    lc["works"] = []
    lc["matrix"] = [{**r, "n": 0, "layers": {}} for r in lc["matrix"]]
    lc["sequences"].update(n_papers=0, n_rows=0, orders=[], loops=[])
    m["steps"].update(n_rows=0, n_works=0)
    _rewrite(ui, "method", m)
    dom = _dom(f"file://{ui}/method.html", tmp_path)
    assert 'data-tab="story"' in dom and 'data-tab="taxonomy"' in dom
    for gone in ("studied", "lifecycle", "steps"):
        assert f'data-tab="{gone}"' not in dom, gone
    assert _chapters(dom)[:1] == ["ch-search"]
    # a hash that asks for a hidden view opens the story
    page = _dom(f"file://{ui}/method.html#tab=studied", tmp_path)
    assert _chapters(page)[:1] == ["ch-search"]
    page = _dom(f"file://{ui}/method.html#layer=core", tmp_path)
    assert _chapters(page)[:1] == ["ch-search"]


def test_review_story_leaves_out_chapters_whose_payload_has_no_data(
    meth: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, m = meth
    so: dict[str, Any] = _payload(ui, "sources")
    so["search"]["identification"] = {"databases": {}, "other": {}, "duplicates_removed": 0}
    _rewrite(ui, "sources", so)
    mi: dict[str, Any] = _payload(ui, "mining")
    mi["miners"]["miners"] = []
    _rewrite(ui, "mining", mi)
    m["taxonomy"]["registered"] = []
    _rewrite(ui, "method", m)
    dom = _dom(f"file://{ui}/method.html", tmp_path)
    assert _chapters(dom) == [
        "ch-screening",
        "ch-fulltext",
        "ch-agreement",
        "ch-checks",
        "ch-written",
    ]
    assert "failed to load" not in _text(dom)


def test_method_story_leaves_out_what_the_payload_lacks(
    meth: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, m = meth
    # a neutral project: only the stage counts, no sequences, steps or taxonomy
    m["lifecycle"]["sequences"].update(n_papers=0, n_rows=0, orders=[], loops=[])
    m["lifecycle"]["stage_mode"] = [
        {"stage": r["stage"], "modes": {}} for r in m["lifecycle"]["stage_mode"]
    ]
    m["lifecycle"]["distinct_stages"] = []
    m["lifecycle"]["layers"] = []
    m["steps"].update(n_rows=0, n_works=0)
    m["taxonomy"]["registered"] = []
    _rewrite(ui, "method", m)
    dom = _dom(f"file://{ui}/method.html#tab=studied", tmp_path)
    assert _chapters(dom) == ["ch-stages"]
    assert "failed to load" not in _text(dom)
    # a review with no search, screening, mining or taxonomy figure names itself
    for name, edit in (
        ("sources", lambda x: x["search"].update(identification={"databases": {}, "other": {}})),
        ("pipeline", lambda x: x.update(stations=[])),
        ("protocol", lambda x: x.update(criteria_excluded={}, protocol={})),
        ("screening", lambda x: x.update(panel={}, two_screeners=[])),
        ("mining", lambda x: x["miners"].update(miners=[])),
    ):
        pay: dict[str, Any] = _payload(ui, name)
        edit(pay)
        _rewrite(ui, name, pay)
    dom = _dom(f"file://{ui}/method.html", tmp_path)
    assert _chapters(dom) == []
    assert "so there is no story to tell" in _text(dom)


def test_method_story_reduced_motion_shows_everything_at_once(
    meth: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _m = meth
    dom = _dom(f"file://{ui}/method.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) >= 5
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_method_page_clicks_raise_no_script_error(meth: tuple[Path, dict[str, Any]]) -> None:
    ui, _m = meth
    result = _drive(ui / "method.html")
    assert result["done"] and not result["errors"], result["errors"][:5]
