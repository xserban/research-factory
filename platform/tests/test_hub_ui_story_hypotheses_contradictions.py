"""The Hypotheses and Contradictions "story" tabs (chapters, numbers, old hash links, reduced motion) in headless Chromium.

A built hub (the `mined_world` fixture) has its hypotheses and contradictions payloads rewritten with known
numbers; the story view must show numbered chapters whose figures equal those payloads (computed, never typed),
keep the old views behind their tab and hash links, leave out chapters the payload has no data for, say plainly
what is missing and which tool fills it, show everything at once under reduced motion and raise no script error.
Skipped without chromium.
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
from tests.test_hub_ui_story_protocol_method import DATES, pct, ulid_at

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(shutil.which("chromium") is None, reason="chromium is not on PATH"),
]


@pytest.fixture
def built(mined_world: Project, tmp_path: Path) -> Path:
    ui = tmp_path / "ui"
    report = hb.build_static(mined_world, ui)
    assert not report.errors, report.errors
    return ui


# ---------------------------------------------------------------- hypotheses


def _entry(
    eid: str, kind: str, share: float | None, support: int, text: str = ""
) -> dict[str, Any]:
    return {
        "entry_id": eid,
        "kind": kind,
        "source": "technique-gap",
        "rank": 1,
        "flags": [],
        "stale_refs": 0,
        "why": [],
        "measures": {
            "support": support,
            "independence": support,
            "verified": 1,
            "verification_total": 1,
            "supportive_share": share,
            "overlap": None,
            "diversity": 1.0,
            "diversity_vs": None,
            "prior_hits": 0,
            "narrow_prior_hits": 0,
            "broad_prior_hits": 0,
            "closed_direction_hit": False,
            "score": 0.5,
            "basis": "live",
        },
        "prior": [],
        "prior_total": 0,
        "recorded_as": None,
        "observation": text,
        "quotes": [],
        "quotes_total": 0,
        "works": [],
        "works_total": 0,
    }


def _lead(lid: str, state: str, text: str, **kw: Any) -> dict[str, Any]:
    return {
        "lead_id": lid,
        "text": text,
        "framework": "",
        "serves_rq": None,
        "state": state,
        "triggers": 1,
        "trigger_kinds": {"work": 1},
        "works": [],
        "prior_total": 0,
        "decision": kw.get("decision"),
        "reason": kw.get("reason"),
        "note": kw.get("note"),
        "entry": None,
        "recorded": kw.get("recorded"),
        "decided": kw.get("decided"),
    }


def _hyp(hid: str, state: str, statement: str, review: str | None, **kw: Any) -> dict[str, Any]:
    last = (
        None
        if review is None
        else {"recommend": review, "failed": kw.get("failed", []), "critic_model": "critic-1"}
    )
    return {
        "hypothesis_id": hid,
        "h_version": 1,
        "state": state,
        "kind": "experiment",
        "statement": statement,
        "falsifier": "A gap under one point.",
        "treatment": "A",
        "baseline": "B",
        "metric": "F1",
        "lead": None,
        "serves_rq": None,
        "flags": [],
        "autonomy": None,
        "reviews": 0 if review is None else 1,
        "reviews_ignored": 0,
        "last_review": last,
        "gates": [],
        "abandon_reason": kw.get("abandon_reason"),
        "conclusion": kw.get("conclusion"),
        "drafted": kw.get("drafted"),
        "registered": kw.get("registered"),
        "abandoned": kw.get("abandoned"),
        "concluded": kw.get("concluded"),
        "review_dates": kw.get("review_dates", []),
    }


def _stamp(day: str, by: str = "alex", kind: str = "human") -> dict[str, str]:
    return {"at": f"{day}T10:00:00+00:00", "by": by, "kind": kind}


def _craft_hypotheses(ui: Path) -> dict[str, Any]:
    p: dict[str, Any] = _payload(ui, "hypotheses")
    items = [
        _hyp(
            "hyp_1",
            "draft",
            "Model A beats model B on findings.",
            None,
            drafted=_stamp("2026-11-23", "claude-1", "agent"),
        ),
        _hyp(
            "hyp_2",
            "reviewed",
            "Prompt length hurts recall.",
            "register",
            drafted=_stamp("2026-11-23", "claude-1", "agent"),
            review_dates=["2026-11-24T09:00:00+00:00"],
        ),
        _hyp(
            "hyp_3",
            "registered",
            "Retrieval helps rare findings.",
            "register",
            conclusion="Kept: the balance of the evidence favours it.",
            drafted=_stamp("2026-11-23", "claude-1", "agent"),
            registered=_stamp("2026-11-24"),
            concluded=_stamp("2026-11-28"),
            review_dates=["2026-11-23T11:00:00+00:00"],
        ),
        _hyp(
            "hyp_4",
            "evaluated",
            "Larger crops help.",
            "revise",
            failed=["falsifier"],
            drafted=_stamp("2026-11-24", "claude-1", "agent"),
        ),
        _hyp(
            "hyp_5",
            "abandoned",
            "Pretraining is irrelevant.",
            "reject",
            abandon_reason="no-runnable-code",
            drafted=_stamp("2026-11-24", "claude-1", "agent"),
            abandoned=_stamp("2026-11-28"),
        ),
    ]
    p["hypotheses"] = {
        "items": items,
        "totals": {
            "draft": 2,
            "reviewed": 1,
            "registered": 2,
            "evaluated": 1,
            "abandoned": 1,
            "superseded": 0,
        },
        "total": 7,
        "cap": 40,
    }
    open_lead = _lead("led_o", "open", "Do crops matter?")
    open_lead["entry"] = _entry("led_o", "lead", 0.25, 4)
    p["leads"] = {
        "by_state": {
            "open": [open_lead],
            "promoted": [
                _lead(
                    "led_p",
                    "promoted",
                    "Retrieval for rare findings",
                    decision="promote",
                    note="Matches RQ4.",
                    recorded=_stamp("2026-11-23", "claude-1", "agent"),
                    decided=_stamp("2026-11-24"),
                )
            ],
            "parked": [
                _lead(
                    "led_k",
                    "parked",
                    "Tokenizer effects",
                    decision="park",
                    note="Later.",
                    recorded=_stamp("2026-11-23", "claude-1", "agent"),
                    decided=_stamp("2026-11-28"),
                )
            ],
            "discarded": [
                _lead(
                    "led_d",
                    "discarded",
                    "Same as an earlier lead",
                    decision="discard",
                    reason="duplicate",
                    note="Seen.",
                )
            ],
        },
        "totals": {"open": 2, "promoted": 2, "parked": 1, "discarded": 1},
        "cap": 30,
    }
    p["queue"] = {
        "order_by": ["independence"],
        "order_rule": "by distinct works",
        "comparability": "",
        "items": [
            _entry("c1", "candidate", 0.75, 8, "Gap: models never compared on rare findings"),
            _entry("c2", "candidate", 0.0, 3, "Challenge: crop size"),
            _entry("c3", "candidate", None, 2, "Combination: retrieval and crops"),
        ],
        "leads_open": [open_lead["entry"]],
        "total_candidates": 30,
        "shown": 3,
        "cap": 20,
        "excluded": 0,
    }
    p["stats"] = {
        "recorded": 6,
        "by_state": {"open": 2, "promoted": 2, "parked": 1, "discarded": 1},
        "decided": 4,
        "promotion_rate": 0.3333,
        "decided_promotion_rate": 0.5,
        "discard_reasons": {"duplicate": 1},
        "by_source": {},
        "hypotheses_drafted": 7,
        "hypotheses_by_state": p["hypotheses"]["totals"],
        "hypotheses_registered": 2,
        "reviews": 4,
        "reviews_by_recommendation": {"register": 2, "revise": 1, "reject": 1},
        "outcomes": {"supported": 1, "refuted": 1},
    }
    p["stages"] = [
        {
            "id": "grounding",
            "label": "Grounding",
            "count": 30,
            "unit": "observations",
            "state": "done",
            "missing": None,
            "made_by": "m",
        },
        {
            "id": "leads",
            "label": "Leads",
            "count": 6,
            "unit": "leads",
            "state": "done",
            "missing": None,
            "made_by": "m",
        },
        {
            "id": "hyp",
            "label": "Hypotheses",
            "count": 7,
            "unit": "hypotheses",
            "state": "done",
            "missing": None,
            "made_by": "m",
        },
    ]
    p["grounding"] = {**p["grounding"], "total": 30, "missing": None}
    p["empty"] = False
    _rewrite(ui, "hypotheses", p)
    return p


@pytest.fixture
def hyp(built: Path) -> tuple[Path, dict[str, Any]]:
    return built, _craft_hypotheses(built)


def test_hypotheses_story_is_the_default_and_old_hash_links_open_the_old_view(
    hyp: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = hyp
    dom = _dom(f"file://{ui}/hypotheses.html", tmp_path)
    assert 'data-tab="story"' in dom and 'data-tab="details"' in dom
    assert _chapters(dom)
    for old, needle in (
        ("#tab=details", "Lead queue"),
        ("#state=promoted", "Retrieval for rare findings"),
        ("#rq=default", "Lead queue"),
    ):
        page = _dom(f"file://{ui}/hypotheses.html{old}", tmp_path)
        assert not _chapters(page), old
        assert needle in _text(page), old


def test_hypotheses_story_chapters_and_numbers_equal_the_payload(
    hyp: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = hyp
    dom = _dom(f"file://{ui}/hypotheses.html", tmp_path)
    ids = _chapters(dom)
    assert ids == [
        "ch-status",
        "ch-balance",
        "ch-evidence",
        "ch-reviews",
        "ch-outcomes",
        "ch-time",
        "ch-engine",
    ]
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, len(ids) + 1)]
    assert 'class="ch-nav"' in dom
    flat = _text(dom)
    # status: 7 hypotheses by current state
    assert "7 hypotheses are recorded" in flat
    for n, label in (
        (2, "Drafted"),
        (1, "Reviewed"),
        (2, "Registered"),
        (1, "Evaluated"),
        (1, "Abandoned"),
    ):
        assert label in flat and f"{n} of 7 · {pct(n, 7)}" in flat, label
    # the researcher's word comes second and shows the written notes
    assert "Matches RQ4." in flat and "Tokenizer effects" in flat and "duplicate" in flat.lower()
    assert "Kept: the balance of the evidence favours it." in flat
    assert "no-runnable-code" in flat.lower().replace(" ", "-") or "No runnable code" in flat
    assert "2 of 4 decided leads were promoted" in flat  # 50%
    # evidence for and against: share supportive, works behind it (the null share is counted, not drawn)
    assert "75% supportive" in flat and "8 works" in flat
    assert "0% supportive" in flat
    assert "1 of 4 entries" in flat or "1 of 4 candidates" in flat or "1 entry" in flat
    # reviews: 4, recommendations, the latest verdict per hypothesis
    assert "4 independent reviews" in flat
    assert f"2 of 4 · {pct(2, 4)}" in flat
    assert "revise" in flat.lower() and "falsifier" in flat
    # outcomes
    assert f"1 of 2 · {pct(1, 2)}" in flat and "Supported" in flat and "Refuted" in flat
    # engine: 30 observations queued, 6 leads recorded
    assert "30 observations" in flat and "6 leads" in flat
    # proposals stay labelled
    assert "proposal" in flat.lower()
    # who decided: the recorded actor, human first
    assert "alex" in flat and "2 of 2 decisions are by a human" in flat
    # over time: 5 drafted, 1 registered, 1 concluded, 1 abandoned; 2 dated reviews; 2 leads recorded, 2 decided
    assert "Over time" in flat and "2026-11-23" in dom and "2026-11-28" in dom
    assert "5 hypotheses drafted" in flat and "2 dated reviews" in flat
    assert "Drafted 5" in flat and "Registered 1" in flat and "Concluded 1" in flat
    assert "Reviews 2" in flat and "Leads recorded 2" in flat and "Leads decided 2" in flat
    # the old "date is missing" caveat is gone
    assert "date on leads, hypotheses" not in flat


def test_hypotheses_story_leaves_out_what_the_payload_lacks(
    hyp: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, p = hyp
    p["stats"]["outcomes"] = {}
    p["stats"]["reviews"] = 0
    p["stats"]["reviews_by_recommendation"] = {}
    for h in p["hypotheses"]["items"]:
        h["last_review"] = None
    p["queue"]["items"] = []
    p["queue"]["leads_open"] = []
    p["leads"]["by_state"]["open"][0]["entry"] = None
    _rewrite(ui, "hypotheses", p)
    dom = _dom(f"file://{ui}/hypotheses.html", tmp_path)
    ids = _chapters(dom)
    assert "ch-outcomes" not in ids and "ch-reviews" not in ids and "ch-evidence" not in ids
    assert ids[0] == "ch-status" and "ch-balance" in ids


def test_hypotheses_story_without_dates_works_as_before(
    hyp: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, p = hyp
    for h in p["hypotheses"]["items"]:
        for k in ("drafted", "registered", "abandoned", "concluded"):
            h.pop(k, None)
        h.pop("review_dates", None)
    for group in p["leads"]["by_state"].values():
        for lead in group:
            lead.pop("recorded", None)
            lead.pop("decided", None)
    _rewrite(ui, "hypotheses", p)
    dom = _dom(f"file://{ui}/hypotheses.html", tmp_path)
    ids = _chapters(dom)
    assert "ch-time" not in ids and ids[0] == "ch-status"
    flat = _text(dom)
    assert "Matches RQ4." in flat and "decisions are by a human" not in flat


def test_hypotheses_story_of_an_empty_project_says_what_is_missing(
    built: Path, tmp_path: Path
) -> None:
    dom = _dom(f"file://{built}/hypotheses.html", tmp_path)
    assert _chapters(dom) == []
    flat = _text(dom)
    assert "so there is no story to tell" in flat and "failed to load" not in flat
    assert "lead_record" in flat and "hypothesis_draft" in flat and "rf-hypothesis-engine" in flat
    # the old view stays one tab away
    assert 'data-tab="details"' in dom


def test_hypotheses_story_reduced_motion_shows_everything_at_once(
    hyp: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = hyp
    dom = _dom(f"file://{ui}/hypotheses.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) >= 5
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_hypotheses_page_clicks_raise_no_script_error(hyp: tuple[Path, dict[str, Any]]) -> None:
    ui, _p = hyp
    result = _drive(ui / "hypotheses.html")
    assert result["done"] and not result["errors"], result["errors"][:5]


# ---------------------------------------------------------------- contradictions


def _side(
    work: str, title: str, ref: str, ctype: str, direction: str, about: str
) -> dict[str, Any]:
    return {
        "ref": f"row:{ref}",
        "work_id": work,
        "title": title,
        "row_key": ref,
        "claim": f"claim of {work} {ref}",
        "claim_type": ctype,
        "direction": direction,
        "about": about,
        "quote": f"claim of {work} {ref}",
        "anchor": "p1",
        "paragraph": f"claim of {work} {ref} in its paragraph.",
        "mark": [0, 5],
    }


def _pair(
    n: int,
    day: str,
    state: str,
    topic_about: str,
    a: tuple[str, str],
    b: tuple[str, str],
    kinds: tuple[str, str],
    proposed: str | None = None,
    decided: tuple[str, str, str, str] | None = None,
) -> dict[str, Any]:
    sa = _side(a[0], f"Paper {a[0]}", a[1], kinds[0], "higher", topic_about)
    sb = _side(b[0], f"Paper {b[0]}", b[1], kinds[1], "lower", topic_about)
    return {
        "id": "ctr_" + ulid_at(DATES[day] + n),
        "state": state,
        "note": f"note {n}",
        "a": sa,
        "b": sb,
        "seed": {
            "hypothesis": sa["claim"],
            "selection": {"layers": ["core"], "include": sorted([a[0], b[0]]), "exclude": []},
        },
        "decide": {
            "confirm": f"factory contradictions confirm {n}",
            "reject": f"factory contradictions reject {n}",
        },
        "proposed": None
        if proposed is None
        else {"at": f"{proposed}T10:00:00Z", "by": "claude-1", "kind": "agent"},
        "decided": None
        if decided is None
        else {
            "at": f"{decided[0]}T10:00:00Z",
            "by": decided[1],
            "kind": "human",
            "decision": decided[2],
            "rationale": decided[3],
        },
    }


def _craft_contradictions(ui: Path) -> dict[str, Any]:
    p: dict[str, Any] = _payload(ui, "contradictions")
    t1 = [
        _pair(
            1,
            "2026-11-23",
            "accepted",
            "recall",
            ("w1", "r1"),
            ("w2", "r2"),
            ("performance", "performance"),
            "2026-11-23",
            ("2026-11-24", "alex", "confirm", "Same metric, different data."),
        ),
        _pair(
            2,
            "2026-11-23",
            "accepted",
            "recall",
            ("w1", "r1"),
            ("w3", "r3"),
            ("performance", "cost"),
            "2026-11-23",
            ("2026-11-28", "alex", "confirm", "Both measure latency."),
        ),
        _pair(
            4,
            "2026-11-28",
            "proposed",
            "recall",
            ("w1", "r4"),
            ("w4", "r5"),
            ("performance", "performance"),
        ),
    ]
    t2 = [
        _pair(
            3,
            "2026-11-24",
            "rejected",
            "latency",
            ("w2", "r6"),
            ("w3", "r7"),
            ("cost", "cost"),
            "2026-11-24",
            ("2026-11-28", "sam", "reject", "Different units."),
        ),
        _pair(5, "2026-11-28", "proposed", "latency", ("w5", "r8"), ("w6", "r9"), ("cost", "cost")),
        _pair(6, "2026-11-28", "stale", "latency", ("w1", "r10"), ("w6", "r11"), ("cost", "cost")),
    ]
    p["topics"] = [
        {"topic": "recall", "count": 3, "pairs": t1},
        {"topic": "latency", "count": 3, "pairs": t2},
    ]
    p["counts"] = {"proposed": 2, "accepted": 2, "rejected": 1, "stale": 1, "all": 6}
    _rewrite(ui, "contradictions", p)
    return p


@pytest.fixture
def con(built: Path) -> tuple[Path, dict[str, Any]]:
    return built, _craft_contradictions(built)


def test_contradictions_story_is_the_default_and_old_hash_links_open_the_old_view(
    con: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = con
    dom = _dom(f"file://{ui}/contradictions.html", tmp_path)
    assert 'data-tab="story"' in dom and 'data-tab="pairs"' in dom
    assert _chapters(dom)
    for old, needle in (
        ("#tab=pairs", "claim of w1 r1"),
        ("#state=proposed", "To decide:"),
        ("#topic=latency", "claim of w5 r8"),
    ):
        page = _dom(f"file://{ui}/contradictions.html{old}", tmp_path)
        assert not _chapters(page), old
        assert needle in _text(page), old


def test_contradictions_story_chapters_and_numbers_equal_the_payload(
    con: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = con
    dom = _dom(f"file://{ui}/contradictions.html", tmp_path)
    ids = _chapters(dom)
    assert ids == ["ch-pairs", "ch-resolution", "ch-kinds", "ch-works", "ch-time"]
    kicks = re.findall(r'class="ch-kick">(\d\d) ·', dom)
    assert kicks == [f"{i:02d}" for i in range(1, len(ids) + 1)]
    flat = _text(dom)
    # how many, by state
    assert "6 pairs of conflicting claims are recorded" in flat
    for n, label in ((2, "Proposed"), (2, "Accepted"), (1, "Rejected"), (1, "Stale")):
        assert label in flat and f"{n} of 6 · {pct(n, 6)}" in flat, label
    # resolution: 3 of the 5 live pairs are decided (stale ones cannot be); 2 accepted, 1 rejected; two wait
    assert "3 of 5 live pairs are decided" in flat
    assert "2 accepted" in flat and "1 rejected" in flat and "2 wait for your decision" in flat
    # kinds: topics and claim types
    assert "recall" in flat and "latency" in flat
    assert f"3 of 6 · {pct(3, 6)}" in flat
    # works: w1 sits in 4 of the 6 pairs
    assert "Paper w1" in flat and f"4 of 6 · {pct(4, 6)}" in flat
    # claims: r1 of w1 sits in 2 pairs (the only claim in more than one)
    assert (
        "Claims in the most pairs" in flat
        and "claim of w1 r1" in flat
        and f"2 of 6 · {pct(2, 6)}" in flat
    )
    # over time: proposed against decided per day, from the recorded times
    for d in ("2026-11-23", "2026-11-24", "2026-11-28"):
        assert d in dom, d
    assert "3 pairs were decided" in flat and "median 4 days" in flat
    assert "Proposed 6" in flat and "Decided 3" in flat
    # who decided: recorded actors, humans first; the rationale is shown
    assert "3 of 3 decisions are by a human" in flat
    assert "alex" in flat and "sam" in flat
    assert "Same metric, different data." in flat and "Different units." in flat
    assert "does not say who decided" not in flat


def test_contradictions_story_leaves_out_what_the_payload_lacks(
    con: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, p = con
    for t in p["topics"]:
        for pair in t["pairs"]:
            pair["id"] = "undated-" + pair["id"][-1]
            pair["proposed"] = pair["decided"] = None
            pair["a"]["claim_type"] = pair["b"]["claim_type"] = ""
            pair["a"]["direction"] = pair["b"]["direction"] = ""
    _rewrite(ui, "contradictions", p)
    dom = _dom(f"file://{ui}/contradictions.html", tmp_path)
    ids = _chapters(dom)
    assert "ch-time" not in ids and "ch-kinds" in ids  # topics remain
    assert ids[:2] == ["ch-pairs", "ch-resolution"]


def test_contradictions_story_with_old_payload_reads_dates_from_ids(
    con: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, p = con
    for t in p["topics"]:
        for pair in t["pairs"]:
            pair.pop("proposed", None)
            pair.pop("decided", None)
    _rewrite(ui, "contradictions", p)
    dom = _dom(f"file://{ui}/contradictions.html", tmp_path)
    assert _chapters(dom) == ["ch-pairs", "ch-resolution", "ch-kinds", "ch-works", "ch-time"]
    flat = _text(dom)
    assert "2026-11-23" in dom and "median" not in flat and "decisions are by a human" not in flat


def test_contradictions_story_of_an_empty_project_says_what_is_missing(
    built: Path, tmp_path: Path
) -> None:
    dom = _dom(f"file://{built}/contradictions.html", tmp_path)
    assert _chapters(dom) == []
    flat = _text(dom)
    assert "so there is no story to tell" in flat and "failed to load" not in flat
    assert "contradiction_propose" in flat
    assert 'data-tab="pairs"' in dom


def test_contradictions_story_reduced_motion_shows_everything_at_once(
    con: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    ui, _p = con
    dom = _dom(f"file://{ui}/contradictions.html", tmp_path, "--force-prefers-reduced-motion")
    assert len(_chapters(dom)) >= 4
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_contradictions_page_clicks_raise_no_script_error(con: tuple[Path, dict[str, Any]]) -> None:
    ui, _p = con
    result = _drive(ui / "contradictions.html")
    assert result["done"] and not result["errors"], result["errors"][:5]
