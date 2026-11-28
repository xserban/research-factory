"""The hub's shared shell and glossary carry no one project's topic (HS-60 to HS-65).

Two fixture projects are built: `plain_world` (no miner listed, so the legacy preset applies) and
`own_world` (a protocol-listed miner of its own, a vision-language review). No project's shell may carry the
first pilot's topic (an AI scientist, a physical lab, ...); a project with miners of its own shows none of the
pilot's field names either, in the glossary, the fields, any built page's HTML or the shared shell source.
The project's own facet labels and layers fill the glossary where it has them.
"""

# ruff: noqa: E501  (fixtures)

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from factory.events.envelope import Actor
from factory.services import hub_build as hb
from factory.services import hub_ui
from factory.services.context import Project
from tests.fulltext_helpers import _ft_world
from tests.helpers import SourcesFor
from tests.miner_helpers import list_miner
from tests.test_hub_facets import _enum, _spec

TOPIC = [
    "AI scientist",
    "agentic",
    "physical lab",
    "several cooperating agents",
    "similar systems",
]
"""Phrases of the first pilot's topic: absent from every project's text."""
PILOT_FIELDS = ["automated span", "Automated span", "human role", "Human role"]
"""The pilot's field names: absent from a project whose miners are its own. (A project with no
miner listed at all gets the legacy preset's facets, HS-61, and shows their labels.)"""
FORBIDDEN = [*TOPIC, *PILOT_FIELDS, "full lifecycle", "tree search"]
PAGE_PHRASES = re.compile(
    r"lifecycle stage|field of science|human role|automated span|research cycle|automate the full"
    r"|idea assessment|research project",
    re.IGNORECASE,
)
"""Wording of the first pilot's miners in single pages: absent from the source of the pages below and
from the payloads of a project that has none of those miners."""
PAYLOAD_LABELS = re.compile(
    r"Lifecycle stage|Field of science|Human role|Automated span|Idea assessment|research cycle|automate the full"
)
"""The same as capitalised labels and sentences, for the payloads (the lenses' method text, which
shares the corpus payload, says `lifecycle stage` in lower case and is outside this guard)."""
PAGE_FILES = ("findings.js", "write.js", "corpus.js", "data.js")
PAGE_PAYLOADS = ("findings", "corpus", "write", "mining")
HUB_UI = Path(hb.__file__).resolve().parents[1] / "hub_ui"


@pytest.fixture
def plain_world(project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor) -> Project:
    """A project with none of the first pilot's miners (so no legacy facets)."""
    _ft_world(project, agent, human, mock_sources)
    return project


@pytest.fixture
def own_world(plain_world: Project, agent: Actor) -> Project:
    """The same, plus one protocol-listed miner of its own (a vision-language review): facets
    `projector` and `llm_size`."""
    list_miner(
        plain_world,
        agent,
        _spec(
            "m-arch",
            _enum("projector", "mlp", "linear", description="How vision reaches the LLM."),
            _enum("llm_size", "small", "large"),
        ),
    )
    return plain_world


def _shell(project: Project, out: Path) -> dict[str, object]:
    hb.build_static(project, out, only={"shell"})
    data: dict[str, object] = json.loads((out / "data/shell.json").read_text(encoding="utf-8"))
    return data


def _flat(shell: dict[str, object]) -> str:
    glossary = shell["glossary"]
    assert isinstance(glossary, dict)
    parts = [" ".join(v) for v in glossary.values()]
    parts += [json.dumps(shell.get("fields", [])), json.dumps(shell.get("facets", []))]
    return "\n".join(parts)


@pytest.mark.parametrize("fixture", ["plain_world", "own_world"])
def test_shell_glossary_has_no_pilot_topic(
    fixture: str, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    project: Project = request.getfixturevalue(fixture)
    flat = _flat(_shell(project, tmp_path / "ui"))
    for phrase in TOPIC:
        assert phrase not in flat, (fixture, phrase)


def test_own_miners_give_the_shell_its_own_wording(own_world: Project, tmp_path: Path) -> None:
    shell = _shell(own_world, tmp_path / "ui")
    flat = _flat(shell)
    for phrase in FORBIDDEN:
        assert phrase not in flat, phrase
    glossary = shell["glossary"]
    assert isinstance(glossary, dict)
    assert glossary["technique"] == ["Projector", "How vision reaches the LLM."]
    assert glossary["architecture"][0] == "Llm size"
    assert "projector" in glossary["miner"][1] and "projector" in glossary["dna"][1]
    fields = shell["fields"]
    assert isinstance(fields, list)
    assert fields[:2] == [["technique", "Projector"], ["architecture", "Llm size"]]


def test_built_pages_have_no_pilot_wording(own_world: Project, tmp_path: Path) -> None:
    project = own_world
    out = tmp_path / "ui"
    hb.build_static(project, out, only={"shell"})
    pages = sorted(out.glob("*.html"))
    assert pages
    for page in pages:
        text = page.read_text(encoding="utf-8")
        for phrase in FORBIDDEN:
            assert phrase not in text, (page.name, phrase)


def test_glossary_takes_the_projects_own_facets_and_layers() -> None:
    facets = [
        {"key": "modality", "label": "Imaging modality", "description": "The scan type."},
        {"key": "task", "label": "Task", "description": ""},
        {"key": "year", "label": "Month", "description": ""},
    ]
    g = hub_ui.project_glossary(facets, ["chest-scans", "unlayered"])
    assert g["technique"] == ("Imaging modality", "The scan type.")
    assert g["architecture"][0] == "Task" and "Task" in g["architecture"][1]
    assert g["span"] == hub_ui.GLOSSARY["span"]  # no third facet: generic text
    assert "imaging modality, task" in g["miner"][1] and "chest-scans" in g["layer"][1]
    assert "unlayered" not in g["layer"][1]
    for key, (_title, text) in g.items():
        for phrase in FORBIDDEN:
            assert phrase not in text, (key, phrase)
    assert hub_ui.project_glossary([], []) == hub_ui.GLOSSARY


def test_shared_shell_source_has_no_pilot_glossary_wording() -> None:
    """Guard: the shared shell and the Python glossary stay generic."""
    sources = {
        "shell.js": (HUB_UI / "shell.js").read_text(encoding="utf-8"),
        "hub_ui.py": Path(hub_ui.__file__).read_text(encoding="utf-8"),
    }
    for name, text in sources.items():
        for phrase in FORBIDDEN[:-1]:
            if name == "hub_ui.py" and phrase in FORBIDDEN_IN_LABELS:
                continue
            assert phrase not in text, (name, phrase)
    for page in ("lenses.js", "explore.js", "flow.js"):
        text = (HUB_UI / "pages" / page).read_text(encoding="utf-8")
        assert not re.search(r"AI scientist|Human role|automated span", text), page


FORBIDDEN_IN_LABELS = {"tree search", "full lifecycle"}  # value labels of the code's readable map


def test_single_page_sources_have_no_pilot_labels() -> None:
    """Guard: the pages' own text (findings, write, corpus, data) names no pilot miner's field."""
    for page in PAGE_FILES:
        text = (HUB_UI / "pages" / page).read_text(encoding="utf-8")
        found = PAGE_PHRASES.findall(text)
        assert not found, (page, found)


@pytest.mark.parametrize("fixture", ["plain_world", "own_world"])
def test_page_payloads_of_a_project_without_the_pilot_miners_have_no_pilot_labels(
    fixture: str, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    project: Project = request.getfixturevalue(fixture)
    out = tmp_path / "ui"
    hb.build_static(project, out, only=set(PAGE_PAYLOADS) | {"shell"})
    for name in PAGE_PAYLOADS:
        if fixture == "plain_world" and name == "corpus":
            continue  # no miner listed: the legacy preset's facets and their labels apply (HS-61)
        text = (out / "data" / f"{name}.json").read_text(encoding="utf-8")
        found = PAYLOAD_LABELS.findall(text)
        assert not found, (fixture, name, found)
    findings = json.loads((out / "data" / "findings.json").read_text(encoding="utf-8"))
    assert findings["cards"] == []  # every card reads a pilot miner this project does not have
    assert findings["cycle"]["stages"] == [] and "vocab" not in findings["cycle"]
    assert "cycle" not in findings["methods"]
