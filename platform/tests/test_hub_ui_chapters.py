"""Unit tests of hub_ui/chapters.js (the shared chapter kit), run under Node over JSON fixtures.

Only the pure helpers and the string plots are loaded (no DOM). Skipped when `node` is not on PATH.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from importlib import resources
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not on PATH")

_KIT = Path(str(resources.files("factory").joinpath("hub_ui", "chapters.js")))


def js(expr: str) -> Any:
    """Evaluate a JS expression with `C` bound to the chapter kit; return its JSON value."""
    code = f"const C=require({json.dumps(str(_KIT))});console.log(JSON.stringify({expr}));"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_pad_and_number_text() -> None:
    assert js("[C.pad2(7), C.pad2(12), C.num(2307), C.num(0), C.num('x'), C.num(null)]") == [
        "07",
        "12",
        "2,307",
        "0",
        "",
        "",
    ]


def test_ratio_and_percent_are_computed_and_guard_zero() -> None:
    assert js("[C.ratio(1, 4), C.ratio(1, 0), C.ratio(1, null)]") == [0.25, None, None]
    assert js("[C.pctText(2252, 2307), C.pctText(1, 1000), C.pctText(0, 10), C.pctText(5, 0)]") == [
        "98%",
        "<1%",
        "0%",
        "",
    ]


def test_xofy_names_both_numbers_and_the_share() -> None:
    assert js("C.xofy(2252, 2307, 'records screened')") == "2,252 of 2,307 records screened (98%)"
    assert js("C.xofy(5, null, 'rows')") == "5 rows"
    assert js("C.xofy(0, 0)") == "0"


@pytest.mark.parametrize(
    ("mx", "top", "step"),
    [(2307, 2500, 500), (7, 8, 2), (100, 100, 20), (0, 1, 1), (-3, 1, 1), (0.8, 0.8, 0.2)],
)
def test_nice_scale_covers_the_maximum_from_zero(mx: float, top: float, step: float) -> None:
    got = js(f"C.niceScale({mx})")
    assert got["max"] == top and got["step"] == step
    assert got["ticks"][0] == 0 and got["ticks"][-1] == got["max"] >= min(mx, got["max"])


def test_clamp_pct_and_token_names() -> None:
    assert js("[C.clampPct(5, 10), C.clampPct(20, 10), C.clampPct(-1, 10), C.clampPct(3, 0)]") == [
        50,
        100,
        0,
        0,
    ]
    assert js("[C.tone('inc'), C.tone('l-core'), C.tone('red;x'), C.tone(null)]") == [
        "var(--inc)",
        "var(--l-core)",
        "var(--mut)",
        "var(--mut)",
    ]


def test_short_title_matches_the_overview_clip() -> None:
    assert js("C.shortTitle('The Quick Brown: a subtitle')") == "Quick Brown"
    assert js("C.shortTitle('A very long title that never ends at all really', 30)").endswith("…")
    assert js("C.shortTitle(null)") == ""


def test_hbars_widths_follow_the_values_and_label_every_bar() -> None:
    rows = [
        {"label": "Screened", "value": 50, "of": 100},
        {"label": "Passed", "value": 25, "of": 50},
    ]
    html = js(f"C.hbars({json.dumps(rows)}, {{max: 100, label: 'Funnel'}})")
    assert 'aria-label="Funnel"' in html
    assert 'aria-label="Screened: 50 of 100 (50%)"' in html
    assert 'aria-label="Passed: 25 of 50 (50%)"' in html
    widths = re.findall(r'ch-hb-bar" style="width:([\d.]+)%', html)
    assert widths == ["50", "25"]
    assert "data-reveal" in html and html.count('tabindex="0"') == 2


def test_hbars_escape_text_and_reject_unknown_tones() -> None:
    rows = [{"label": "<b>x</b>", "value": 1, "of": 2, "tone": "red;background:url(x)"}]
    html = js(f"C.hbars({json.dumps(rows)})")
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html
    assert "url(" not in html and "--c:var(--mut)" in html


def test_hbars_not_applicable_row_has_no_bar() -> None:
    html = js("C.hbars([{label: 'Extraction', value: null, note: 'declare the schema first'}])")
    assert "ch-hb-bar" not in html and "declare the schema first" in html


def test_columns_stack_to_the_computed_total_and_name_each_category() -> None:
    opts = {
        "cats": [{"label": "d1"}, {"label": "d2"}],
        "series": [
            {"key": "a", "label": "a", "tone": "acc", "values": [3, 0]},
            {"key": "b", "label": "b", "tone": "inc", "values": [1, 2]},
        ],
    }
    svg = js(f"C.columns({json.dumps(opts)})")
    assert 'aria-label="d1: 4 (a 3, b 1)"' in svg
    assert 'aria-label="d2: 2"' in svg
    assert svg.count("<rect") == 3  # the zero value draws no mark
    assert "http" not in svg


def test_line_has_axes_a_reference_and_annotation_marks() -> None:
    opts = {
        "points": [0, 1, 1, 2, 4],
        "xMax": 5,
        "yMax": 4,
        "ref": {"y1": 4},
        "notes": [{"x": 3, "label": "half found"}],
    }
    svg = js(f"C.line({json.dumps(opts)})")
    assert "ch-ln" in svg and "ch-ref" in svg and 'aria-label="half found"' in svg
    assert js("C.line({points: []})").count("ch-ln") == 0  # an empty series draws no line


def test_chapter_numbers_the_kicker_and_escapes_the_lead() -> None:
    spec = {
        "id": "a b",
        "n": 3,
        "kicker": "Screened",
        "title": "T",
        "lead": "<i>2 of 3</i>",
        "count": "2 of 3",
        "body": "<p>x</p>",
    }
    html = js(f"C.chapter({json.dumps(spec)})")
    assert 'id="ch-ab"' in html and "03 · Screened" in html
    assert "&lt;i&gt;2 of 3&lt;/i&gt;" in html and "<p>x</p>" in html
    assert 'aria-labelledby="ch-ab-t"' in html


def test_nav_uses_buttons_never_anchors() -> None:
    html = js("C.nav([{id: 'a', n: 1, label: 'One'}, {id: 'b', n: 2, label: 'Two'}])")
    assert html.count("<button") == 2 and "<a " not in html and 'data-go="ch-a"' in html


def test_no_colour_literal_in_the_kit() -> None:
    src = _KIT.read_text(encoding="utf-8")
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", src)
