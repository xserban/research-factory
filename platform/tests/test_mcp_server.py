import json
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent

from factory.clock import FixedClock
from factory.config import Settings
from factory.mcp.server import build_server
from factory.services.context import Project


def _body(res: CallToolResult) -> dict[str, Any]:
    block = res.content[0]
    assert isinstance(block, TextContent)
    body: dict[str, Any] = json.loads(block.text)
    return body


@pytest.mark.anyio
async def test_project_status_tool(settings: Settings, project: Project, clock: FixedClock) -> None:
    server = build_server(settings, clock=clock)
    async with Client(server) as client:
        names = [t.name for t in (await client.list_tools()).tools]
        assert names == [
            "project_status",
            "whoami",
            "search_run",
            "search_chase",
            "search_slice",
            "dedup_run",
            "ranking_compute",
            "gate_status",
            "gate_audit_pending",
            "gate_audit_label",
            "watch_status",
            "watch_run",
            "feed_list",
            "feed_run",
            "feed_status",
            "notice_list",
            "conclusion_status",
            "digest_get",
            "notice_assess",
            "question_record",
            "seed_add",
            "seed_list",
            "probe_run",
            "protocol_record",
            "protocol_from_template",
            "review_view",
            "review_record",
            "review_reply",
            "protocol_press_review",
            "protocol_amend",
            "screen_next",
            "screen_record",
            "screen_agreement",
            "calibration_label",
            "audit_sample",
            "audit_record",
            "screen_check_draw",
            "screen_check_label",
            "screen_check_example",
            "screen_check_report",
            "protocol_deviation",
            "report_prisma",
            "ledger_view",
            "budget_status",
            "report_methods",
            "inbox_add",
            "inbox_resolve",
            "inbox_list",
            "grey_search_report",
            "report_discovery",
            "report_evidence",
            "export_bibliography",
            "trace",
            "check",
            "fulltext_fetch",
            "fulltext_status",
            "library_adoptable",
            "library_adopt",
            "document_read",
            "extract_next",
            "extract_record",
            "extract_agreement",
            "extract_audit_sample",
            "extract_audit_record",
            "mine_next",
            "mine_record",
            "mine_status",
            "miner_register",
            "miner_list",
            "taxonomy_view",
            "taxonomy_list",
            "taxonomy_diff",
            "taxonomy_coverage",
            "taxonomy_propose",
            "taxonomy_proposals",
            "taxonomy_agreement",
            "page_brief",
            "page_record",
            "page_list",
            "mine_disagreements",
            "mine_resolve",
            "miner_calibration_label",
            "mine_import",
            "mine_reopen",
            "import_status",
            "import_coverage",
            "contribution_next",
            "contribution_record",
            "references_extract",
            "references_status",
            "reference_layer_next",
            "reference_layer_record",
            "reference_layer_status",
            "references_list",
            "reference_decide",
            "snowball_round",
            "snowball_compare",
            "snowball_core_list",
            "relation_propose",
            "idea_propose",
            "graph_status",
            "graph_query",
            "graph_export",
            "technique_landscape",
            "technique_view",
            "technique_neighbors",
            "technique_gaps",
            "technique_combinations",
            "technique_challenges",
            "lead_candidates",
            "lead_queue",
            "lead_stats",
            "vocabulary_propose",
            "card_create",
            "card_assert",
            "card_view",
            "intuition_next",
            "interpretation_record",
            "interpretation_list",
            "concept_propose",
            "concept_link",
            "match_query",
            "finder_contradictions",
            "finder_gaps",
            "contradiction_propose",
            "region_propose",
            "region_propose_member",
            "region_snapshot",
            "region_status",
            "region_query",
            "lead_record",
            "lead_decide",
            "hypothesis_draft",
            "hypothesis_view",
            "hypothesis_review_next",
            "hypothesis_review",
            "hypothesis_register",
            "label_apply",
            "consolidation_next",
            "consolidation_propose",
            "term_list",
            "view_onion",
            "view_coverage",
            "view_timeline",
            "view_horizon",
            "briefing_get",
            "writing_outline",
            "draft_create",
            "draft_next",
            "draft_write",
            "draft_status",
            "draft_verify_next",
            "draft_verify_record",
            "draft_render",
            "draft_release",
            "manuscript_verify_next",
            "manuscript_read",
            "manuscript_verify_record",
            "experiment_design",
            "experiment_view",
            "xrun_register",
            "xrun_list",
            "registry_query",
            "benchmark_ledger_view",
            "protocol_view",
            "question_view",
            "document_status",
            "report_search",
            "flow_works",
            "flow_skipped",
            "flow_trail",
            "extraction_status",
            "contribution_status",
            "contribution_items",
            "relation_list",
            "idea_list",
            "concept_list",
            "lead_list",
            "hypothesis_list",
            "card_list",
            "experiment_list",
            "draft_list",
            "draft_repin",
            "draft_reorder",
            "dedup_merges",
            "merge_revert",
            "lessons_list",
            "curation_propose",
            "task_release",
            "review_request",
            "review_list",
            "review_decide",
            "appraisal_next",
            "appraisal_record",
            "appraisal_status",
            "decision_suggest",
            "decision_select",
            "decision_list",
            "decision_view",
            "develop_render",
            "progress_status",
            "selection_resolve",
            "corpus_search",
            "chat_verify",
            "chat_sections",
            "paper_profiles",
            "claims_digest",
            "chat_candidates",
            "sheet_open",
            "sheet_argue",
            "sheet_close",
            "sheet_list",
            "sheet_view",
            "answer_record",
            "answer_list",
            "answer_view",
            "chat_request_next",
            "chat_request_view",
            "spar_role_next",
            "spar_reading_record",
            "spar_readings_view",
            "sheet_check",
            "spar_coverage_record",
        ]
        res = await client.call_tool("project_status", {"project": "demo"})
        body = _body(res)
    assert body["ok"] is True
    assert body["data"]["slug"] == "demo"
    assert body["data"]["rigor_mode"] == "pilot"


@pytest.mark.anyio
async def test_unknown_project_returns_structured_error(
    settings: Settings, clock: FixedClock
) -> None:
    server = build_server(settings, clock=clock)
    async with Client(server) as client:
        res = await client.call_tool("project_status", {"project": "ghost"})
        body = _body(res)
    assert body == {"ok": False, "errors": [{"field": "project", "reason": "unknown project"}]}


@pytest.mark.anyio
async def test_malformed_slug_returns_structured_error(
    settings: Settings, clock: FixedClock
) -> None:
    server = build_server(settings, clock=clock)
    async with Client(server) as client:
        res = await client.call_tool("project_status", {"project": "Bad_Slug"})
        body = _body(res)
    assert body["ok"] is False
    assert body["errors"][0]["field"] == "project"
