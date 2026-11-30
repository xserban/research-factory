"""The work ledger and the flow by source reconcile with the PRISMA flow (flow transparency)."""

from factory.events.envelope import Actor
from factory.model.decisions import DecisionLevel
from factory.model.search import QueryKind, QuerySpec
from factory.services.context import Project
from factory.services.dedup import active_merges, canonical_work_stubs, canonical_works, dedup_run
from factory.services.flow_ledger import (
    TOTAL,
    flow_by_source,
    flow_ledger,
    ledger_reconciles,
    source_group,
)
from factory.services.fulltext_screening import fulltext_queue
from factory.services.prisma import prisma_flow
from factory.services.probe import run_probe
from factory.services.search import ProvenanceStub, list_work_stubs, list_works
from tests.fulltext_helpers import _ft_world, _ta_world
from tests.helpers import SourcesFor, _seed_item, bind_ids
from tests.screening_helpers import _corpus, _ingest, _settle


def test_source_group_is_a_pure_grouping() -> None:
    assert source_group([]) == "other"
    assert source_group(["arxiv", "arxiv"]) == "arxiv-only"
    assert source_group(["openalex"]) == "openalex-only"
    assert source_group(["openalex", "arxiv"]) == "both"
    assert source_group(["pubmed", "arxiv"]) == "arxiv+pubmed"


def test_ledger_has_one_row_per_record_and_reconciles(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    _ft_world(project, agent, human, mock_sources)
    rows = flow_ledger(project)
    ids = [row.work_id for row in rows]
    assert len(ids) == len(set(ids))
    assert set(ids) >= {work.id for work in list_works(project)}
    assert ledger_reconciles(project) == []
    total = flow_by_source(project)[TOTAL]
    flow = prisma_flow(project)
    assert total.screened == flow.screened
    assert total.ft_included == flow.full_text.included
    assert sum(g.screened for k, g in flow_by_source(project).items() if k != TOTAL) == (
        total.screened
    )


def test_full_text_states_follow_the_boxes(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    _ta_world(project, agent, human, mock_sources)
    total = flow_by_source(project)[TOTAL]
    boxes = prisma_flow(project).full_text
    assert total.ft_not_sought == boxes.not_sought
    assert total.ft_attempted_failed == boxes.not_retrieved
    assert total.ft_retrieved == boxes.eligible
    assert total.ft_not_sought + total.ft_attempted_failed + total.ft_retrieved == total.ta_included
    failed = [r for r in flow_ledger(project) if r.ft_state == "attempted-failed"]
    assert failed and all(r.ft_reasons for r in failed)
    assert all(r.ft_outcome is None for r in flow_ledger(project))


def test_reconcile_accepts_a_computed_ledger_and_flags_a_drift(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    _ft_world(project, agent, human, mock_sources)
    rows = flow_ledger(project)
    assert ledger_reconciles(project, rows) == []
    drifted = [
        row.model_copy(update={"ft_state": "not-sought"}) if row.ft_state == "retrieved" else row
        for row in rows
    ]
    if any(row.ft_state == "retrieved" for row in rows):
        problems = ledger_reconciles(project, drifted)
        assert any("not sought" in p for p in problems)
        assert any("eligible" in p for p in problems)


def test_ft_state_follows_the_queue_so_retrieved_matches_eligible(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    _ft_world(project, agent, human, mock_sources)
    queue = fulltext_queue(project)
    by_id = {row.work_id: row for row in flow_ledger(project)}
    assert {e.work_id for e in queue.eligible} == {
        w for w, row in by_id.items() if row.ft_state == "retrieved"
    }
    assert all(by_id[w].ft_state in {"not-sought", "attempted-failed"} for w in queue.not_retrieved)


def test_canonical_work_stubs_matches_canonical_works_including_description_rank(
    explore_project: Project, fake_sources: SourcesFor
) -> None:
    # Primary wins `_rank` (more identifiers + abstract), while absorbed wins `_description_rank`
    # (`journal-article` vs `other`) and supplies the canonical title and year.
    pages = [
        [
            {
                "title": "Untyped Draft",
                "authors": ["Ada Zhou"],
                "year": 2021,
                "openalex": "W9001",
                "doi": "10.1000/desc-rank",
                "type": "other",
                "abstract": "Long abstract so _rank chooses this record as primary.",
            },
            {
                "title": "Published Journal Title",
                "authors": ["Ada Zhou"],
                "year": 2024,
                "openalex": "W9001",
                "type": "journal-article",
            },
            {"title": "Standalone Paper", "authors": ["Ben Li"], "year": 2023},
            {"title": "Undated Paper", "authors": ["Cai Wu"]},
        ]
    ]
    _ingest(explore_project, fake_sources, pages)
    dedup_run(explore_project)

    [merge] = active_merges(explore_project)
    works = canonical_works(explore_project)
    stubs = canonical_work_stubs(explore_project)

    expected = [
        (
            w.id,
            w.title,
            w.dates.year,
            tuple(ProvenanceStub(p.source, p.run_id, p.query_id, p.method) for p in w.provenance),
        )
        for w in works
    ]
    actual = [(s.id, s.title, s.year, s.provenance) for s in stubs]
    assert actual == expected

    merged_stub = next(s for s in stubs if s.id == merge.primary)
    assert merged_stub.title == "Published Journal Title"
    assert merged_stub.year == 2024


def test_list_work_stubs_matches_list_works_and_filters_probe(
    project: Project, agent: Actor, human: Actor, mock_sources: SourcesFor
) -> None:
    protocol_id = _corpus(project, agent, human, mock_sources)
    _settle(project, agent, human, protocol_id)
    probe = QuerySpec(source="openalex", kind=QueryKind.KEYWORD, text="attention")
    run_probe(
        project,
        agent,
        [probe],
        sources=mock_sources(openalex=[_seed_item(999)]),
        decision_ids=bind_ids(project, agent, DecisionLevel.PROBE),
    )

    for include_probe in (False, True):
        works = list_works(project, include_probe=include_probe)
        stubs = list_work_stubs(project, include_probe=include_probe)
        expected = [
            (
                w.id,
                w.title,
                w.dates.year,
                tuple(
                    ProvenanceStub(p.source, p.run_id, p.query_id, p.method) for p in w.provenance
                ),
            )
            for w in works
        ]
        assert [(s.id, s.title, s.year, s.provenance) for s in stubs] == expected
