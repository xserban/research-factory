"""Events of the conductor's review loop (plan 2026-11-28-review-loops): `review.*`.

A loop step (`frame`, `write`) alternates a proposer session and a reviewer session. The reviewer
records one verdict per round; the proposer answers the blocking findings of a `revise` verdict
before the next round. Both are agent acts with provenance. The platform numbers the rounds and
the findings and fingerprints the step's output; the end of the loop is computed
(`conductor.review_ended`). Pure value types.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from factory.model.base import StrictModel
from factory.model.conductor import CONDUCTOR_ID_RE
from factory.model.screening import NonBlank

Verdict = Literal["accept", "revise"]
Severity = Literal["blocking", "minor"]
ReplyAction = Literal["addressed", "declined"]
FINDING_ID_RE = r"^R[1-9][0-9]*\.F[1-9][0-9]*$"


class FindingInput(StrictModel):
    """One finding as the reviewer states it: what is wrong and where. `repeats` names the id of
    an earlier finding that this one restates (it is still open)."""

    severity: Severity
    target: NonBlank
    """Where: a slot, criterion, query, section or sentence of the step's output."""
    text: NonBlank
    repeats: str | None = Field(default=None, pattern=FINDING_ID_RE)


class Finding(FindingInput):
    finding_id: str = Field(pattern=FINDING_ID_RE)


class ReviewVerdictRecorded(StrictModel):
    conductor_id: str = Field(pattern=CONDUCTOR_ID_RE)
    step: int = Field(ge=0)
    stage_id: NonBlank
    round: int = Field(ge=1)
    verdict: Verdict
    findings: tuple[Finding, ...] = ()
    summary: NonBlank
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    """The platform's hash of the step's output as it was reviewed."""

    @model_validator(mode="after")
    def _accept_has_no_blocking(self) -> ReviewVerdictRecorded:
        if self.verdict == "accept" and any(f.severity == "blocking" for f in self.findings):
            raise ValueError("an accept verdict carries no blocking finding")
        if self.verdict == "revise" and not any(f.severity == "blocking" for f in self.findings):
            raise ValueError("a revise verdict names at least one blocking finding")
        return self


class Reply(StrictModel):
    finding_id: str = Field(pattern=FINDING_ID_RE)
    action: ReplyAction
    note: NonBlank


class ReviewReplyRecorded(StrictModel):
    """The proposer's answers to the blocking findings of round `round`'s verdict."""

    conductor_id: str = Field(pattern=CONDUCTOR_ID_RE)
    step: int = Field(ge=0)
    round: int = Field(ge=1)
    replies: tuple[Reply, ...] = Field(min_length=1)


class ReviewReleased(StrictModel):
    """A human let the conductor continue past a loop that escaped with blocking findings open
    (pause `review-disputed`, tiers other than brief and deep)."""

    conductor_id: str = Field(pattern=CONDUCTOR_ID_RE)
    step: int = Field(ge=0)
    note: NonBlank
