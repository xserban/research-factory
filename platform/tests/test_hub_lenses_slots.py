"""The four lens slots take their names from the miner fields of the project (researcher's ruling of
2026-11-28): two projects with different miners give different labels, an unfed slot is reported as
such, and the first pilot's preset keeps the pilot's own names from its specs."""

# ruff: noqa: F811  (fixtures)

from __future__ import annotations

from factory.events.envelope import Actor
from factory.services import hub_build as hb
from factory.services import hub_lenses
from factory.services.context import Project
from tests.miner_helpers import list_miner
from tests.test_hub_facets import _enum, _spec, arch, base  # noqa: F401  (fixtures)


def test_slots_follow_the_miner_fields_of_a_chest_ct_style_project(arch: Project) -> None:
    slots = hb.build_lenses(hb.HubContext(arch))["slots"]
    assert list(slots) == list(hub_lenses.DNA_DIMS)
    assert slots["technique"] == {
        "label": "Projector",
        "description": "How vision reaches the LLM.",
        "source": "m-arch.projector",
    }
    assert slots["architecture"]["label"] == "Llm size"
    assert slots["architecture"]["source"] == "m-arch.llm_size"
    assert slots["span"]["source"] == "m-model.vision_input"
    # three facets feed three slots; the fourth is fed by nothing and says so
    assert slots["human"] == {"label": "human", "description": "", "source": ""}
    flat = str(slots)
    assert not any(n in flat for n in ("Automated span", "Human role", "Human position"))


def test_a_second_project_with_other_miners_gets_other_labels(base: Project, agent: Actor) -> None:
    list_miner(
        base,
        agent,
        _spec(
            "m-trial",
            _enum("dose", "low", "high", description="Dose of the tracer."),
            _enum("endpoint", "survival", "response"),
        ),
    )
    slots = hb.build_lenses(hb.HubContext(base))["slots"]
    assert slots["technique"] == {
        "label": "Dose",
        "description": "Dose of the tracer.",
        "source": "m-trial.dose",
    }
    assert slots["architecture"]["label"] == "Endpoint"
    assert slots["span"]["source"] == "" and slots["human"]["source"] == ""
    assert "Projector" not in str(slots)


def test_a_project_with_no_miner_has_no_fed_slot(base: Project) -> None:
    # the first pilot's preset applies when nothing is listed, but nothing feeds its fields
    slots = hb.build_lenses(hb.HubContext(base))["slots"]
    assert {s["source"] for s in slots.values()} == {""}


def test_first_pilot_preset_names_come_from_its_listed_miners(base: Project, agent: Actor) -> None:
    classification = tuple(
        _enum(f, "x") for f in ("technique_primary", "architecture_primary", "field_primary")
    )
    mapping = tuple(_enum(f, "x") for f in ("human_position", "automated_span"))
    list_miner(base, agent, _spec("m-classification", *classification))
    list_miner(base, agent, _spec("m-mapping", *mapping))
    slots = hb.build_lenses(hb.HubContext(base))["slots"]
    assert slots["technique"]["source"] == "m-classification.technique_primary"
    assert slots["span"] == {
        "label": "Automated span",
        "description": "",
        "source": "m-mapping.automated_span",
    }
    assert slots["human"]["label"] == "Human position"


def test_lenses_payload_is_keyed_on_the_facet_setting_and_miner_registration() -> None:
    assert hb.reads("lenses", "hub.facets_set")
    assert hb.reads("lenses", "miner.registered")
