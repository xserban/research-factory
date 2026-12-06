"""Grounding lookup for a paper review: novelty and missing baselines (slice R, step 5, ruling 7).

Declares: `paperreview_ground`, `GroundedResult`, `GroundedTermResult`, `cited_work_ids`. The only
module that writes `paper_review.grounded`.

Invariants:
- The caller is an agent of the skill `rf-paper-review` outside a pass; any role, a reviewer or not.
  A run blocked by unconfirmed ingest flags refuses it (R-144).
- The agent supplies terms it read from the manuscript: from 1 to `MAX_GROUND_TERMS`, each from 1 to
  `MAX_TERM_CHARS` characters with a searchable word, distinct, none copying `MIN_ECHO` characters
  of the manuscript. The platform runs the corpus search (keyword, the term as a phrase) of each.
- A work the manuscript already cites (a resolved or proposed citation, not rejected) is left out.
  At most `MAX_GROUND_RESULTS` works per term, in the order of the search.
- The event holds the terms, work ids per term and the corpus horizon (latest search date per
  source); never a title and never text of the manuscript. A term with no result carries the fixed
  wording `not in this corpus`. The lookup creates no finding: the reviewer decides.
- A refusal carries fixed reasons and field names, never the manuscript's text, and writes nothing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import JsonValue, ValidationError

from factory.errors import FactoryValidationError, ValidationIssue
from factory.events.envelope import Actor
from factory.model.manuscripts import MIN_ECHO, CitationDecision
from factory.model.paper_reviews import (
    MAX_GROUND_RESULTS,
    MAX_GROUND_TERMS,
    MAX_TERM_CHARS,
    NOT_IN_CORPUS,
    REVIEW_SKILL,
    GroundedTerm,
    PaperReviewGrounded,
)
from factory.services.context import Project
from factory.services.corpus_search import corpus_search
from factory.services.manuscripts import (
    citation_rows,
    manuscript_text,
    refuse_pass_session,
    require_manuscript,
)
from factory.services.paper_reviews import refuse_blocked, require_run
from factory.services.search import get_work
from factory.services.selection import SelectionSpec
from factory.services.view_corpus import search_horizon, years_of


def _refuse(field: str, reason: str) -> FactoryValidationError:
    return FactoryValidationError([ValidationIssue(field, reason)])


@dataclass(frozen=True)
class GroundedWorkResult:
    work_id: str
    title: str
    year: int | None


@dataclass(frozen=True)
class GroundedTermResult:
    """A term, the uncited corpus works found and `not in this corpus` when there are none."""

    term: str
    works: tuple[GroundedWorkResult, ...]
    statement: str | None


@dataclass(frozen=True)
class GroundedResult:
    event_id: str
    terms: tuple[GroundedTermResult, ...]
    horizon: dict[str, str]


def _folded(value: str) -> str:
    return " ".join(value.split()).casefold()


def _check_terms(terms: Sequence[str], body: str) -> list[str]:
    """The terms trimmed, or a refusal naming `terms`."""
    if not terms or len(terms) > MAX_GROUND_TERMS:
        raise _refuse("terms", f"from 1 to {MAX_GROUND_TERMS} terms")
    kept = [t.strip() for t in terms]
    if any(not t or len(t) > MAX_TERM_CHARS for t in kept):
        raise _refuse("terms", f"a term has from 1 to {MAX_TERM_CHARS} characters")
    if any(not any(ch.isalnum() for ch in t) for t in kept):
        raise _refuse("terms", "a term has a searchable word")
    if len({_folded(t) for t in kept}) != len(kept):
        raise _refuse("terms", "a term is given once")
    text = _folded(body)
    for t in kept:
        said = _folded(t)
        if any(said[i : i + MIN_ECHO] in text for i in range(len(said) - MIN_ECHO + 1)):
            raise _refuse("terms", "a term does not copy the manuscript's text")
    return kept


def cited_work_ids(project: Project, manuscript_id: str) -> set[str]:
    """The works the manuscript cites: a key matched to a work (resolved or proposed) that no human
    rejected."""
    return {
        c.work_id
        for c in citation_rows(project, manuscript_id).values()
        if c.work_id is not None and c.decision is not CitationDecision.REJECT
    }


def paperreview_ground(
    project: Project, run_id: str, terms: Sequence[str], *, actor: Actor
) -> GroundedResult:
    """Look up each term in this project's corpus, leave out the works the manuscript cites, record
    the lookup and return it. Refused, with nothing written: an actor that is not an agent of the
    skill `rf-paper-review` outside a pass (`actor`, `skill`, `session`); an unknown or blocked run
    (`run_id`); no term or too many, a term blank, long, unsearchable, repeated or copying the
    manuscript (`terms`)."""
    if actor.kind != "agent":
        raise _refuse("actor", "a grounding lookup is an agent's")
    if not str(actor.skill).startswith(REVIEW_SKILL):
        raise _refuse("skill", f"a lookup is written under the skill {REVIEW_SKILL}")
    refuse_pass_session(project, actor.session)
    project.index.sync()
    run = require_run(project, run_id)
    refuse_blocked(run)
    body = manuscript_text(project, require_manuscript(project, run.manuscript_id))
    kept = _check_terms(terms, body)
    cited = cited_work_ids(project, run.manuscript_id)
    found: list[list[str]] = []
    for term in kept:
        phrase = '"' + term.replace('"', " ") + '"'
        result = corpus_search(
            project,
            [phrase],
            SelectionSpec(),
            limit=MAX_GROUND_RESULTS + len(cited),
            per_work_limit=1,
        )
        ids: list[str] = []
        for hit in result.hits:
            if hit.work_id not in cited and hit.work_id not in ids:
                ids.append(hit.work_id)
        found.append(ids[:MAX_GROUND_RESULTS])
    horizon = search_horizon(project)
    try:
        payload = PaperReviewGrounded(
            run_id=run_id,
            terms=[
                GroundedTerm(term=t, work_ids=ids, statement=NOT_IN_CORPUS if not ids else None)
                for t, ids in zip(kept, found, strict=True)
            ],
            horizon=horizon,
        )
    except ValidationError:
        raise _refuse("terms", "the lookup does not validate") from None
    with project.index.exclusive():
        project.index.sync()
        refuse_blocked(require_run(project, run_id))
        blob = project.blobs.put_json({"run_id": run_id, "terms": list[JsonValue](kept)})
        event = project.events.make(
            "paper_review.grounded",
            payload,
            actor,
            refs=[run_id, run.manuscript_id],
            input_blob=blob,
        )
        project.record([event])
    return GroundedResult(
        event_id=event.id,
        terms=tuple(_described(project, g) for g in payload.terms),
        horizon=dict(horizon),
    )


def described_works(project: Project, work_ids: Sequence[str]) -> list[GroundedWorkResult]:
    """Title and year of each work from its record, in the order given; a work with no record has
    an empty title."""
    with project.index.connect() as conn:
        years = years_of(conn, list(work_ids))
    out: list[GroundedWorkResult] = []
    for w in work_ids:
        record = get_work(project, w)
        out.append(GroundedWorkResult(w, "" if record is None else record.title, years.get(w)))
    return out


def _described(project: Project, g: GroundedTerm) -> GroundedTermResult:
    return GroundedTermResult(
        term=g.term, works=tuple(described_works(project, g.work_ids)), statement=g.statement
    )


__all__ = [
    "GroundedResult",
    "GroundedTermResult",
    "GroundedWorkResult",
    "cited_work_ids",
    "described_works",
    "paperreview_ground",
]
