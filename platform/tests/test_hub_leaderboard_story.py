"""The Leaderboard "The story" tab (chapter kit) in headless Chromium on a built hub (HS-20 to HS-22).

The page is built by the real build, its `leaderboard` payload is replaced by one made from a fixture (three
tasks), and a driver reads the chapters, sets a scope and switches tabs. Figures in the chapters must equal
`hub_leaderboard.rank` over the same rows; the scope hides rows and says how many; reduced motion shows
everything; the page raises no script error. Skipped without chromium.
"""

# ruff: noqa: E501, F811, RUF001  (embedded JavaScript, fixtures, en dash in plot text)

from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from factory.services import hub_build as hb
from factory.services import hub_leaderboard as lb
from factory.services.context import Project
from tests.test_hub_build import mined_world, world  # noqa: F401  (fixtures)
from tests.test_hub_leaderboard import baseline_world, res, vocab
from tests.test_hub_leaderboard import world as mkworld
from tests.test_hub_payloads_flow import listed_miners  # noqa: F401  (fixture)
from tests.test_hub_ui_chapters_pages import _dom

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(shutil.which("chromium") is None, reason="chromium is not on PATH"),
]

DRIVER = r"""<script>
(async function () {
  const out = {};
  const tick = ms => new Promise(r => setTimeout(r, ms));
  for (let i = 0; i < 80 && !document.querySelector('.ch'); i++) await tick(100);
  const S = window.HUB_SCOPE, txt = id => { const e = document.getElementById(id); return e ? e.textContent.trim() : null; };
  const snap = () => ({
    ids: [...document.querySelectorAll('.ch')].map(c => c.id),
    kicks: [...document.querySelectorAll('.ch-kick')].map(e => e.textContent.trim()),
    leads: [...document.querySelectorAll('.ch-lead')].map(e => e.textContent.trim()),
    counts: [...document.querySelectorAll('.ch-n')].map(e => e.textContent.trim()),
    hidden: txt('lbHidden'), bars: document.querySelectorAll('.ch-hb-bar').length,
    nav: document.querySelectorAll('.ch-nav .ch-pill').length,
  });
  out.s0 = snap();
  out.pressed0 = document.querySelector('#lbTabs [aria-pressed=true]').dataset.t;
  out.story0 = document.getElementById('lbStory').textContent;
  S.set({from: '2026-01'}); await tick(300);
  out.s1 = snap(); out.story1 = document.getElementById('lbStory').textContent;
  S.reset(); await tick(300);
  document.querySelector('#lbTabs [data-t=tables]').click(); await tick(200);
  out.tablesCards = document.querySelectorAll('.lb-card h3').length; out.hash = location.hash;
  out.storyGone = !document.getElementById('lbStory');
  document.querySelector('#lbTabs [data-t=story]').click(); await tick(200);
  out.backToStory = !!document.querySelector('.ch');
  location.hash = '#task=classification'; await tick(300);
  out.linkTab = document.querySelector('#lbTabs [aria-pressed=true]').dataset.t;
  out.errors = window.__errs || [];
  const pre = document.createElement('pre'); pre.id = 'lbout'; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
})();
</script>"""


def fixture_payload() -> dict[str, Any]:
    data = baseline_world()
    extra = [
        res("o3", "w2", "Mine3", "0.7", dataset="CT RATE"),
        res("o4", "w3", "Mine4", "0.6"),
        res("g1", "w1", "GenA", "31.5", task="report generation", metric="bleu", dataset="MIMIC"),
        res("g2", "w2", "GenB", "29.0", task="report generation", metric="bleu", dataset="MIMIC"),
        res("g3", "w3", "GenC", "27.25", task="report generation", metric="bleu", dataset="MIMIC"),
        res("v1", "w4", "VqaA", "0.5", task="vqa", metric="accuracy", dataset="VQA-RAD"),
    ]
    rows = [r for rs in data.rows.values() for r in rs] + extra
    works = list(data.sets.included)
    v = vocab("dataset", {"ct-rate": ("CT RATE",)})
    return lb.payload_from(mkworld(rows, works, published=dict(data.published)), v)


def _install(out: Path, payload: dict[str, Any]) -> Path:
    text = json.dumps(payload, sort_keys=True)
    (out / "data" / "leaderboard.json").write_text(text, encoding="utf-8")
    (out / "data" / "leaderboard.js").write_text(
        f'window.HUB_DATA=window.HUB_DATA||{{}};HUB_DATA["leaderboard"]={text};\n', encoding="utf-8"
    )
    return out / "leaderboard.html"


def _f3(v: float) -> str:
    return f"{round(v, 3):g}"


def _lead(t: dict[str, Any]) -> str:
    name = " · ".join(x for x in (t["dataset"], t["setting"], t["metric"]) if x)
    k = min(6, len(t["top"]))
    spread = _f3(t["top"][0]["value"] - t["top"][k - 1]["value"])
    return f"{name}: {t['models']} models; the top {k} lie within {spread}."


@pytest.fixture
def run(world: Project, tmp_path: Path) -> dict[str, Any]:
    out = tmp_path / "ui"
    assert not hb.build_static(world, out).errors
    payload = fixture_payload()
    page = _install(out, payload)
    src = page.read_text(encoding="utf-8")
    head, _, tail = src.rpartition("</body>")
    page.write_text(head + DRIVER + "</body>" + tail, encoding="utf-8")
    dom = _dom(f"file://{page}", tmp_path, "--virtual-time-budget=20000")
    start = dom.find('<pre id="lbout">')
    assert start >= 0, dom[:800]
    body = dom[start + len('<pre id="lbout">') :]
    got = json.loads(html.unescape(body[: body.index("</pre>")]))
    return {"got": got, "payload": payload, "dir": out}


def test_default_tab_is_the_story_with_a_chapter_per_task_and_one_on_comparability(
    run: dict[str, Any],
) -> None:
    got, payload = run["got"], run["payload"]
    assert got["pressed0"] == "story" and not got["errors"], got["errors"][:5]
    tasks = {r["t"] for r in payload["rows"]}
    assert tasks == {"classification", "report generation", "vqa"}
    s = got["s0"]
    assert s["ids"] == ["ch-t1", "ch-t2", "ch-t3", "ch-comparability"]
    assert s["kicks"] == [
        f"{i:02d} · {k}"
        for i, k in enumerate(["Classification", "Report generation", "Vqa", "Comparability"], 1)
    ]
    assert s["nav"] == 4 and s["bars"] > 0
    # papers per task decide the order: classification has the most papers
    whole = lb.rank(payload["rows"])
    cls = [t for t in whole["tables"] if t["task"] == "classification"]
    assert cls and _lead(max(cls, key=lambda t: t["models"])) in s["leads"][0]
    [gen] = [t for t in whole["tables"] if t["task"] == "report generation"]
    assert s["leads"][1].startswith(_lead(gen))
    assert "no table has enough models" in s["leads"][2]  # one vqa row: no ranked table
    n_rows = len(payload["rows"])
    assert s["leads"][3].startswith(
        f"{n_rows:,} of {n_rows:,} result rows (100%) are in scope; 0 baseline rows are hidden"
    )
    assert s["hidden"] is None  # no scope: nothing hidden, nothing said


def test_figures_in_the_chapters_equal_the_payload(run: dict[str, Any]) -> None:
    got, payload = run["got"], run["payload"]
    text = got["story0"]
    whole = lb.rank(payload["rows"])
    for t in whole["tables"]:
        for r in t["top"]:
            assert _f3(r["value"]) in text, r
    [b] = whole["baselines"]
    assert f"{_f3(b['min'])} – {_f3(b['median'])} – {_f3(b['max'])}" in text
    assert f"{b['papers']} papers" in text
    merged = sum(1 for r in payload["rows"] if any(p[0] != p[1] for p in (r["d"], r["s"], r["x"])))
    assert merged >= 1 and f"{merged} rows had a vocabulary merge applied" in got["s0"]["leads"][-1]
    papers_cls = len({r["w"] for r in payload["rows"] if r["t"] == "classification"})
    assert got["s0"]["counts"][0] == f"{papers_cls} papers"


def test_scope_hides_rows_says_how_many_and_rerenders(run: dict[str, Any]) -> None:
    got, payload = run["got"], run["payload"]
    in_scope = {w["id"] for w in payload["works"] if w["published"] >= "2026-01"}
    scoped = lb.rank(payload["rows"], in_scope)
    assert scoped["hidden_baseline_rows"] == 2
    s1 = got["s1"]
    assert s1["hidden"].startswith("2 baseline rows hidden (source paper out of scope)")
    n_in = sum(1 for r in payload["rows"] if r["w"] in in_scope)
    n = len(payload["rows"])
    assert s1["leads"][-1].startswith(f"{n_in:,} of {n:,} result rows")
    assert "2 baseline rows are hidden by the scope" in s1["leads"][-1]
    assert "Re-reported baselines" in got["story1"]
    [b] = scoped["baselines"]
    assert f"{_f3(b['min'])} – {_f3(b['median'])} – {_f3(b['max'])}" in got["story1"]
    assert "The scope bar applies" in got["story1"] and "The scope bar applies" not in got["story0"]
    # the tables tab and the hash link stay reachable
    assert got["tablesCards"] >= 1 and "tab=tables" in got["hash"] and got["storyGone"]
    assert got["backToStory"] and got["linkTab"] == "tables"


def test_reduced_motion_shows_every_chapter_at_once(run: dict[str, Any], tmp_path: Path) -> None:
    out: Path = run["dir"]
    page = out / "leaderboard.html"
    page.write_text(page.read_text(encoding="utf-8").replace(DRIVER, ""), encoding="utf-8")
    (tmp_path / "rm").mkdir()
    dom = _dom(f"file://{page}", tmp_path / "rm", "--force-prefers-reduced-motion")
    assert len(re.findall(r'<section class="ch[^"]*" id="ch-', dom)) == 4
    assert "ch-js" not in dom
    tags = re.findall(r"<[a-z]+ [^>]*data-reveal[^>]*>", dom)
    assert tags and all("ch-in" in t for t in tags), [t for t in tags if "ch-in" not in t][:2]


def test_a_project_without_result_rows_gets_no_chapters(world: Project, tmp_path: Path) -> None:
    out = tmp_path / "ui"
    assert not hb.build_static(world, out).errors
    payload = fixture_payload()
    payload["rows"] = []
    page = _install(out, payload)
    (tmp_path / "empty").mkdir()
    dom = _dom(f"file://{page}", tmp_path / "empty")
    assert "No result rows to rank." in dom and '<section class="ch' not in dom
