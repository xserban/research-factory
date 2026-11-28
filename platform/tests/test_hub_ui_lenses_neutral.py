"""The Lenses page names its four slots from the project's miner fields (ruling of 2026-11-28).

A built hub (the `mined_world` fixture) has its `lenses` payload rewritten as two projects that are not the first
pilot's: one whose slots are fed by chest-CT miner fields, one with a slot fed by nothing. The page is loaded in
headless Chromium; it must show the project's labels and sources, name no pilot category, say which slot is fed by
nothing, and raise no script error. Skipped without chromium.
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
from tests.test_hub_ui_chapters_pages import _dom, _payload, _rewrite, _text
from tests.test_hub_ui_clicks import _drive

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(shutil.which("chromium") is None, reason="chromium is not on PATH"),
]

PILOT_WORDS = ["Automated span", "Human role", "automated span", "human role", "AI scientist"]


@pytest.fixture
def built(mined_world: Project, tmp_path: Path) -> Path:
    ui = tmp_path / "ui"
    report = hb.build_static(mined_world, ui)
    assert not report.errors, report.errors
    return ui


def _slots(ui: Path, slots: dict[str, dict[str, str]]) -> dict[str, Any]:
    lz: dict[str, Any] = _payload(ui, "lenses")
    lz["slots"] = slots
    _rewrite(ui, "lenses", lz)
    return lz


CT = {
    "technique": {
        "label": "Training objective",
        "description": "How the model is trained.",
        "source": "m-arch.objective",
    },
    "architecture": {"label": "LLM training", "description": "", "source": "m-arch.llm_trained"},
    "span": {"label": "Supervision", "description": "", "source": "m-arch.supervision"},
    "human": {
        "label": "Language component",
        "description": "",
        "source": "m-model.language_component",
    },
}


def test_slot_labels_follow_the_project_and_no_pilot_name_appears(
    built: Path, tmp_path: Path
) -> None:
    _slots(built, CT)
    flat = _text(_dom(f"file://{built}/lenses.html#lens=chains", tmp_path))
    for label in ("Training objective", "LLM training", "Supervision", "Language component"):
        assert label in flat, label
    assert "m-arch.objective" in flat and "m-model.language_component" in flat
    for word in PILOT_WORDS:
        assert word not in flat, (
            word,
            flat[max(0, flat.index(word) - 150) : flat.index(word) + 100],
        )
    assert "No miner field feeds" not in flat


def test_a_slot_fed_by_nothing_says_so_and_a_second_project_has_other_names(
    built: Path, tmp_path: Path
) -> None:
    other = {k: dict(v) for k, v in CT.items()}
    other["technique"] = {"label": "Dose", "description": "", "source": "m-trial.dose"}
    other["span"] = {"label": "span", "description": "", "source": ""}
    other["human"] = {"label": "human", "description": "", "source": ""}
    _slots(built, other)
    flat = _text(_dom(f"file://{built}/lenses.html#lens=matrix", tmp_path))
    assert "Dose" in flat and "Training objective" not in flat
    assert re.search(r"No miner field feeds span ?, human in this project", flat), flat[:300]
    for word in PILOT_WORDS:
        assert word not in flat, (
            word,
            flat[max(0, flat.index(word) - 150) : flat.index(word) + 100],
        )


def test_lenses_page_with_project_slots_raises_no_script_error(built: Path) -> None:
    _slots(built, CT)
    result = _drive(built / "lenses.html")
    assert result["done"] and not result["errors"], result["errors"][:5]
