"""Paper review runs: identifiers, events and read models (slice R, plan R-A and R-B).

Invariants:
- No event here holds a manuscript's text: a segment and a finding's span are offsets into the
  stored text; the prose an agent writes (`label`, `rationale`, `fix`) is bounded.
- Every integer is bounded here, so the fold cannot overflow a column.
- No field, enum or event carries a verdict on the manuscript: no score, no accept or reject
  (R-141). `Severity` grades a finding, never the paper.
- Ingest flags (R-144) state a kind, a count and start offsets, never the flagged text.
- A segmentation states coverage computed by the service: `covered` plus the gaps equals
  `body_chars`, and every segment lies inside the body.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Final, Literal, Self

from pydantic import Field, field_validator, model_validator

from factory.model.base import StrictModel
from factory.model.identity import ULID_RE
from factory.model.manuscripts import MANUSCRIPT_ID_RE, MAX_LABEL, MAX_OFFSET, Offset

RUN_ID_RE = rf"^prv_{ULID_RE}$"
SEGMENT_ID_RE = rf"^prs_{ULID_RE}$"
FINDING_ID_RE = rf"^prf_{ULID_RE}$"
REVIEW_SKILL = "rf-paper-review"
"""The skill of the segmenter, reviewer and synthesiser sessions (agent actors of these events)."""
MAX_SEGMENTS = 200
MAX_GAPS = MAX_SEGMENTS + 1
"""The gaps of a body covered by at most `MAX_SEGMENTS` ranges number at most this."""
MAX_RATIONALE = 1200
MAX_FIX = 600
MAX_ACTIONS = 5000
MAX_FLAG_OFFSETS = 20
MAX_GROUND_TERMS = 10
"""Task or method terms one grounding lookup takes."""
MAX_TERM_CHARS = 80
MAX_GROUND_RESULTS = 10
"""Uncited works kept per term."""
NOT_IN_CORPUS: Final = "not in this corpus"
"""The fixed wording for a term with no result; an agent cannot upgrade it to a claim of absence."""
ABSENCE_NOTICE = (
    "Absence from this corpus is not absence from the literature; searched sources and dates:"
)
"""The fixed sentence the report puts before the searched sources and their dates (IDEA-144)."""
MAX_SOURCES = 50
"""The first start offsets of a flagged kind that an event keeps; the count states the rest."""

RunId = Annotated[str, Field(pattern=RUN_ID_RE)]
SegmentId = Annotated[str, Field(pattern=SEGMENT_ID_RE)]
FindingId = Annotated[str, Field(pattern=FINDING_ID_RE)]


class ReviewMode(StrEnum):
    """Changes only report wording and the access rule, never the pipeline (spec ruling 2)."""

    OWN = "own"
    STUDENT = "student"
    REFEREE = "referee"


class Tier(StrEnum):
    LIGHT = "light"
    STANDARD = "standard"
    DEEP = "deep"


PASSES_BY_TIER: dict[Tier, int] = {Tier.LIGHT: 1, Tier.STANDARD: 1, Tier.DEEP: 2}
"""Independent reviewer passes a segment of each tier gets (spec step 3)."""


class FlagKind(StrEnum):
    """What an ingest scan flags in the manuscript text (R-144): never a verdict on the paper."""

    INVISIBLE_UNICODE = "invisible-unicode"
    HIDDEN_LATEX = "hidden-latex"
    HIDDEN_HTML = "hidden-html"
    INSTRUCTION_LIKE = "instruction-like"


class FindingKind(StrEnum):
    EXPERIMENTAL_DESIGN = "experimental-design"
    UNSUPPORTED_CLAIM = "unsupported-claim"
    CITATION = "citation"
    REFERENCE = "reference"
    MISSING_BASELINE = "missing-baseline"
    NOVELTY = "novelty"
    STATISTICS = "statistics"
    REPRODUCIBILITY = "reproducibility"
    CLARITY = "clarity"
    CONSISTENCY = "consistency"
    OTHER = "other"


class Severity(StrEnum):
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"


class SynthesisAction(StrEnum):
    KEEP = "keep"
    MERGE = "merge"
    DROP = "drop"


def _is_a_date(value: str) -> str:
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError("a date as YYYY-MM-DD") from None
    return value


# --- Events ---


class IngestFlag(StrictModel):
    """One kind of flagged text: how many matches and where the first start. No text (R-144)."""

    kind: FlagKind
    count: int = Field(ge=1, le=MAX_OFFSET)
    offsets: list[Offset] = Field(default_factory=list, max_length=MAX_FLAG_OFFSETS)


class PaperReviewOpened(StrictModel):
    """A review run of one manuscript. `horizon` is the corpus horizon (spec ruling 7). A run with
    `flags` is blocked until a human's `paper_review.confirmed`."""

    run_id: str = Field(pattern=RUN_ID_RE)
    manuscript_id: str = Field(pattern=MANUSCRIPT_ID_RE)
    mode: ReviewMode
    confidential: bool
    horizon: str = Field(min_length=10, max_length=10)
    flags: list[IngestFlag] = Field(default_factory=list, max_length=len(FlagKind))

    @field_validator("horizon")
    @classmethod
    def _horizon_is_a_date(cls, value: str) -> str:
        return _is_a_date(value)

    @model_validator(mode="after")
    def _one_flag_per_kind(self) -> Self:
        if len({f.kind for f in self.flags}) != len(self.flags):
            raise ValueError("a kind is flagged once")
        return self


class PaperReviewConfirmed(StrictModel):
    """A human confirms that the flagged manuscript may be read by agent sessions (R-144)."""

    run_id: str = Field(pattern=RUN_ID_RE)


class PaperReviewTierSet(StrictModel):
    """A human overrides a segment's tier before any of its passes is claimed (spec step 3)."""

    run_id: str = Field(pattern=RUN_ID_RE)
    segment_id: str = Field(pattern=SEGMENT_ID_RE)
    tier: Tier


class SegmentEntry(StrictModel):
    """A segment as a character range of the manuscript text; `end` is exclusive. Segments may
    overlap."""

    segment_id: str = Field(pattern=SEGMENT_ID_RE)
    start: int = Field(ge=0, le=MAX_OFFSET)
    end: int = Field(ge=1, le=MAX_OFFSET)
    tier: Tier
    label: str = Field(min_length=1, max_length=MAX_LABEL)

    @model_validator(mode="after")
    def _is_a_range(self) -> Self:
        if self.start >= self.end:
            raise ValueError("a segment is not empty")
        if not self.label.strip():
            raise ValueError("a label is not blank")
        return self


class GapEntry(StrictModel):
    """A range of the body no segment covers. `end` is exclusive."""

    start: int = Field(ge=0, le=MAX_OFFSET)
    end: int = Field(ge=1, le=MAX_OFFSET)

    @model_validator(mode="after")
    def _is_a_range(self) -> Self:
        if self.start >= self.end:
            raise ValueError("a gap is not empty")
        return self


class PaperReviewSegmented(StrictModel):
    """The segments of a run and the coverage the service computed over the body."""

    run_id: str = Field(pattern=RUN_ID_RE)
    body_chars: int = Field(ge=1, le=MAX_OFFSET)
    segments: list[SegmentEntry] = Field(min_length=1, max_length=MAX_SEGMENTS)
    covered: int = Field(ge=0, le=MAX_OFFSET)
    gaps: list[GapEntry] = Field(default_factory=list, max_length=MAX_GAPS)

    @model_validator(mode="after")
    def _coverage_is_consistent(self) -> Self:
        if len({s.segment_id for s in self.segments}) != len(self.segments):
            raise ValueError("segment ids are distinct")
        if any(s.end > self.body_chars for s in self.segments):
            raise ValueError("a segment lies inside the body")
        last = 0
        for gap in self.gaps:
            if gap.start < last or gap.end > self.body_chars:
                raise ValueError("gaps are in order, inside the body, without overlap")
            last = gap.end
        if self.covered + sum(g.end - g.start for g in self.gaps) != self.body_chars:
            raise ValueError("covered and the gaps make up the body")
        return self


class PaperReviewFinding(StrictModel):
    """A located finding. `quote_span` is offsets into the manuscript, never its text; the service
    verifies it lies in the leased segment (R-140)."""

    finding_id: str = Field(pattern=FINDING_ID_RE)
    run_id: str = Field(pattern=RUN_ID_RE)
    segment_id: str = Field(pattern=SEGMENT_ID_RE)
    kind: FindingKind
    severity: Severity
    quote_span: tuple[Offset, Offset]
    rationale: str = Field(min_length=1, max_length=MAX_RATIONALE)
    fix: str | None = Field(default=None, max_length=MAX_FIX)

    @model_validator(mode="after")
    def _span_is_not_empty(self) -> Self:
        if self.quote_span[0] >= self.quote_span[1]:
            raise ValueError("a span is not empty")
        if not self.rationale.strip():
            raise ValueError("a rationale is not blank")
        return self


class SynthesisEntry(StrictModel):
    """What the synthesis does with one finding: `keep` (optionally regraded), `merge` into a kept
    finding, or `drop`. Every finding stays in the log. A `severity` on a keep regrades that
    finding; on a merge it regrades the merge target (the most severe regrade named wins)."""

    finding_id: str = Field(pattern=FINDING_ID_RE)
    action: SynthesisAction
    into: str | None = Field(default=None, pattern=FINDING_ID_RE)
    severity: Severity | None = None
    rationale: str = Field(min_length=1, max_length=MAX_RATIONALE)

    @model_validator(mode="after")
    def _follows_the_action(self) -> Self:
        if (self.into is not None) != (self.action is SynthesisAction.MERGE):
            raise ValueError("only a merge names its target")
        if self.into == self.finding_id:
            raise ValueError("a finding is not merged into itself")
        if self.severity is not None and self.action is SynthesisAction.DROP:
            raise ValueError("a dropped finding is not regraded")
        return self


class PaperReviewSynthesized(StrictModel):
    run_id: str = Field(pattern=RUN_ID_RE)
    actions: list[SynthesisEntry] = Field(min_length=1, max_length=MAX_ACTIONS)

    @model_validator(mode="after")
    def _is_coherent(self) -> Self:
        by_id = {a.finding_id: a for a in self.actions}
        if len(by_id) != len(self.actions):
            raise ValueError("a finding has one action")
        for a in self.actions:
            if a.into is not None:
                target = by_id.get(a.into)
                if target is None or target.action is not SynthesisAction.KEEP:
                    raise ValueError("a merge target is kept in the same synthesis")
        return self


class GroundedTerm(StrictModel):
    """One term of a grounding lookup and the ids of the corpus works it found that the manuscript
    does not cite. `statement` is the fixed wording `not in this corpus` exactly when none was
    found. Ids only: no title, no text of the manuscript."""

    term: str = Field(min_length=1, max_length=MAX_TERM_CHARS)
    work_ids: list[str] = Field(default_factory=list, max_length=MAX_GROUND_RESULTS)
    statement: Literal["not in this corpus"] | None = None

    @model_validator(mode="after")
    def _statement_follows_the_results(self) -> Self:
        if not self.term.strip():
            raise ValueError("a term is not blank")
        if len(set(self.work_ids)) != len(self.work_ids):
            raise ValueError("a work is listed once per term")
        if (self.statement is not None) != (not self.work_ids):
            raise ValueError("the wording `not in this corpus` goes with no result, and only then")
        return self


class PaperReviewGrounded(StrictModel):
    """A grounding lookup (spec step 5, ruling 7): the terms an agent read from the manuscript, the
    uncited corpus works found for each, and the corpus horizon (latest search date per source)
    when it ran. It creates no finding: the reviewer decides."""

    run_id: str = Field(pattern=RUN_ID_RE)
    terms: list[GroundedTerm] = Field(min_length=1, max_length=MAX_GROUND_TERMS)
    horizon: dict[str, str] = Field(default_factory=dict, max_length=MAX_SOURCES)

    @model_validator(mode="after")
    def _is_coherent(self) -> Self:
        if len({t.term.casefold() for t in self.terms}) != len(self.terms):
            raise ValueError("a term is looked up once")
        for source, day in self.horizon.items():
            if not source.strip() or len(source) > MAX_LABEL:
                raise ValueError("a source is a short name")
            _is_a_date(day)
        return self


# --- Read models ---


class RunRow(StrictModel):
    run_id: str
    manuscript_id: str
    mode: ReviewMode
    confidential: bool
    horizon: str
    segmented: bool
    body_chars: int | None
    covered: int | None
    flags: list[IngestFlag] = Field(default_factory=list)
    confirmed: bool = False

    @property
    def blocked(self) -> bool:
        """Flagged and not yet confirmed by a human: no agent session reads or writes (R-144)."""
        return bool(self.flags) and not self.confirmed


class SegmentRow(StrictModel):
    segment_id: str
    run_id: str
    ordinal: int
    start: int
    end: int
    tier: Tier
    label: str


class FindingRow(StrictModel):
    finding_id: str
    run_id: str
    segment_id: str
    kind: FindingKind
    severity: Severity
    span_start: int
    span_end: int
    rationale: str
    fix: str | None
    session: str


class SynthesisRow(StrictModel):
    run_id: str
    finding_id: str
    action: SynthesisAction
    into: str | None
    severity: Severity | None
    rationale: str


# --- Served and reported: derived, never stored. Only `SegmentText` holds manuscript text, as
# data served to a reader; it is never written to an event. ---


class PaperTask(StrictModel):
    """A leased reviewer task: ids, tier, pass number and offsets, never text."""

    task_id: str
    run_id: str
    manuscript_id: str
    segment_id: str
    tier: Tier
    pass_no: int
    start: int
    end: int


class SegmentText(StrictModel):
    """Manuscript text served as data. `start` and `end` are the offsets of `text` in the stored
    manuscript text, so a span a reviewer records is `start` plus a position in `text`."""

    run_id: str
    manuscript_id: str
    segment_id: str | None
    start: int
    end: int
    text: str


class ReportFinding(StrictModel):
    """A finding as the report lists it. `severity` is the one in force (the synthesis's regrade,
    else the reviewer's); `merged` lists the findings folded into it; `status` is `kept` after a
    synthesis, `pending` before one or for a finding it left out."""

    finding_id: str
    segment_id: str
    segment_label: str
    kind: FindingKind
    severity: Severity
    span_start: int
    span_end: int
    rationale: str
    fix: str | None
    status: str
    merged: list[str]


class ReportCoverage(StrictModel):
    segments: int
    body_chars: int | None
    covered: int | None
    gaps: list[tuple[int, int]]
    passes_done: int
    passes_open: int
    findings: int
    kept: int
    merged: int
    dropped: int
    pending: int
    parse_problems: list[str] = Field(default_factory=lambda: ["none recorded"])
    """Parse problems the manuscript service recorded; it records none, so `none recorded`."""
    tier_overrides: int = 0
    derived_references: int = 0


class ReportIngest(StrictModel):
    """The ingest flags of the run and whether a human confirmed them (R-144)."""

    flags: list[IngestFlag] = Field(default_factory=list)
    confirmed: bool = False


class DerivedFinding(StrictModel):
    """A finding the platform derived from the manuscript tables, not written by a reviewer:
    a cited key that did not resolve, with the ordinals of the sentences citing it. Ids and
    ordinals only."""

    kind: FindingKind
    key: str
    state: str
    sentence_ordinals: list[int]
    derived: bool = True


class GroundedWork(StrictModel):
    """A corpus work the manuscript does not cite, as the report lists it: id, title and year from
    the work record, never text of the manuscript."""

    work_id: str
    title: str
    year: int | None = None


class ReportGroundedTerm(StrictModel):
    """One looked-up term and the uncited works found; `statement` is `not in this corpus` when
    there are none."""

    term: str
    works: list[GroundedWork]
    statement: str | None = None


class ReportGrounding(StrictModel):
    """Counts read from the manuscript verification tables (R-C), and the novelty and baseline
    lookups of the run. `terms` lists, per term, uncited corpus works: candidates for a
    `missing-baseline` or `novelty` finding, never findings themselves. `searched` is the corpus
    horizon of the latest lookup; `notice` the fixed sentence about absence."""

    verdicts: dict[str, int]
    unresolved_citations: int
    terms: list[ReportGroundedTerm] = Field(default_factory=list)
    searched: dict[str, str] = Field(default_factory=dict)
    notice: str | None = None


class PaperReport(StrictModel):
    """Findings by severity then location, a coverage block and the grounding counts. No score, no
    recommendation (R-141); the same log gives the same report byte for byte (R-132)."""

    run_id: str
    manuscript_id: str
    mode: ReviewMode
    horizon: str
    synthesized: bool
    findings: list[ReportFinding]
    dropped: list[str]
    coverage: ReportCoverage
    grounding: ReportGrounding
    ingest: ReportIngest = Field(default_factory=ReportIngest)
    derived_findings: list[DerivedFinding] = Field(default_factory=list)


class HubFinding(StrictModel):
    """A finding as a page of an open run shows it; a confidential run has none of these."""

    finding_id: str
    kind: FindingKind
    severity: Severity
    span_start: int
    span_end: int
    rationale: str


class HubRun(StrictModel):
    """One run as the hub and the cross-project feed list it (R-143): ids, mode, horizon and
    counts. `detail` is None for a confidential run, whose findings never leave it."""

    run_id: str
    manuscript_id: str
    mode: ReviewMode
    confidential: bool
    horizon: str
    segments: int
    findings: int
    by_severity: dict[str, int]
    detail: list[HubFinding] | None
