"""Paper review events: validation at the boundary (slice R, plan R-A task 1)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from factory.events.catalog import default_catalog
from factory.model.paper_reviews import (
    PASSES_BY_TIER,
    PaperReviewFinding,
    PaperReviewOpened,
    PaperReviewSegmented,
    PaperReviewSynthesized,
    Tier,
)
from tests.paper_review_helpers import pid

MSC = "msc_01JZ9Q3K5M7N8P0R2S4T6V8W0X"


def opened(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "run_id": pid("prv", 1),
        "manuscript_id": MSC,
        "mode": "own",
        "confidential": False,
        "horizon": "2026-12-01",
    }
    return {**body, **over}


def segmented(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "run_id": pid("prv", 1),
        "body_chars": 100,
        "segments": [
            {"segment_id": pid("prs", 1), "start": 0, "end": 60, "tier": "standard", "label": "A"}
        ],
        "covered": 60,
        "gaps": [{"start": 60, "end": 100}],
    }
    return {**body, **over}


def finding(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "finding_id": pid("prf", 1),
        "run_id": pid("prv", 1),
        "segment_id": pid("prs", 1),
        "kind": "statistics",
        "severity": "major",
        "quote_span": [5, 20],
        "rationale": "The comparison has no variance estimate.",
        "fix": None,
    }
    return {**body, **over}


def action(n: int, kind: str = "keep", **over: Any) -> dict[str, Any]:
    return {"finding_id": pid("prf", n), "action": kind, "rationale": "Same issue.", **over}


def test_the_four_events_are_registered() -> None:
    names = default_catalog().names()
    assert {
        "paper_review.opened",
        "paper_review.segmented",
        "paper_review.finding",
        "paper_review.synthesized",
    } <= set(names)


def test_passes_follow_the_tier() -> None:
    assert [PASSES_BY_TIER[t] for t in (Tier.LIGHT, Tier.STANDARD, Tier.DEEP)] == [1, 1, 2]


def test_opened_validates() -> None:
    assert PaperReviewOpened.model_validate(opened()).mode.value == "own"
    for bad in (
        opened(horizon="2026-13-01"),
        opened(horizon="next week"),
        opened(mode="verdict"),
        opened(run_id="prv_x"),
        opened(manuscript_id="x"),
        opened(extra=1),
    ):
        with pytest.raises(ValidationError):
            PaperReviewOpened.model_validate(bad)


def test_segmented_validates_coverage() -> None:
    assert PaperReviewSegmented.model_validate(segmented()).covered == 60
    long = {"segment_id": pid("prs", 2), "start": 0, "end": 101, "tier": "light", "label": "B"}
    one = segmented()["segments"][0]
    for bad in (
        segmented(segments=[]),
        segmented(segments=[long]),  # beyond the body
        segmented(segments=[{**one, "start": 60, "end": 60}]),
        segmented(segments=[{**one, "label": " "}]),
        segmented(segments=[{**one, "label": "x" * 81}]),
        segmented(segments=[one, {**one, "start": 10, "end": 20}]),  # a repeated id
        segmented(covered=61),  # covered and gaps must make up the body
        segmented(gaps=[{"start": 50, "end": 100}]),
        segmented(gaps=[{"start": 60, "end": 120}], covered=60),
    ):
        with pytest.raises(ValidationError):
            PaperReviewSegmented.model_validate(bad)


def test_overlapping_segments_validate() -> None:
    a = {"segment_id": pid("prs", 1), "start": 0, "end": 70, "tier": "light", "label": "A"}
    b = {"segment_id": pid("prs", 2), "start": 50, "end": 100, "tier": "deep", "label": "B"}
    ok = segmented(segments=[a, b], covered=100, gaps=[])
    assert len(PaperReviewSegmented.model_validate(ok).segments) == 2


def test_finding_validates() -> None:
    assert PaperReviewFinding.model_validate(finding()).quote_span == (5, 20)
    for bad in (
        finding(quote_span=[20, 20]),
        finding(quote_span=[-1, 3]),
        finding(kind="verdict"),
        finding(severity="fatal"),
        finding(rationale=""),
        finding(rationale=" "),
        finding(rationale="x" * 1201),
        finding(fix="x" * 601),
        finding(score=3),
    ):
        with pytest.raises(ValidationError):
            PaperReviewFinding.model_validate(bad)


def test_no_event_carries_a_verdict_or_a_score() -> None:
    for model in (
        PaperReviewOpened,
        PaperReviewSegmented,
        PaperReviewFinding,
        PaperReviewSynthesized,
    ):
        names = set(model.model_fields)
        assert not names & {"score", "verdict", "recommendation", "accept", "reject"}


def test_synthesis_validates() -> None:
    ok = {
        "run_id": pid("prv", 1),
        "actions": [action(1), action(2, "merge", into=pid("prf", 1)), action(3, "drop")],
    }
    assert len(PaperReviewSynthesized.model_validate(ok).actions) == 3
    regrade = {"run_id": pid("prv", 1), "actions": [action(1, severity="minor")]}
    assert PaperReviewSynthesized.model_validate(regrade)
    run = pid("prv", 1)
    for actions in (
        [],
        [action(1), action(1)],  # one action per finding
        [action(1, "merge")],  # a merge names its target
        [action(1, into=pid("prf", 2))],  # only a merge names one
        [action(1, "merge", into=pid("prf", 1))],  # not into itself
        [action(2, "merge", into=pid("prf", 1))],  # target absent from the synthesis
        [action(1, "drop"), action(2, "merge", into=pid("prf", 1))],  # target not kept
        [action(1, "drop", severity="minor")],  # only a kept finding is regraded
    ):
        with pytest.raises(ValidationError):
            PaperReviewSynthesized.model_validate({"run_id": run, "actions": actions})
