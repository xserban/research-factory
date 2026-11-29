"""The fingerprint of a review-loop step's output (plan 2026-11-28-review-loops): the frame's
question, protocol and seeds, or the write step's drafts, hashed as the platform reads them when a
verdict is recorded. Not an evidence output: it reads the drafts only to tell whether a revision
changed them (`review_loop.loop_end`, escape `repeat`).
"""

from __future__ import annotations

import hashlib

from pydantic import JsonValue

from factory.canonical import canonical_json
from factory.services.context import Project


def _frame_output(project: Project) -> JsonValue:
    from factory.services.protocol import current_protocol
    from factory.services.question import current_question
    from factory.services.seeds import all_seeds

    question = current_question(project)
    protocol = current_protocol(project)
    return {
        "question": None if question is None else question.spec.model_dump(mode="json"),
        "protocol": None if protocol is None else protocol.spec.model_dump(mode="json"),
        "seeds": [s.model_dump(mode="json") for s in all_seeds(project)],
    }


def _write_output(project: Project) -> JsonValue:
    from factory.services.drafts import list_drafts, live_sentences

    return [
        {
            "draft_id": d.draft_id,
            "title": d.title,
            "sentences": [
                {
                    "section": r.section_id,
                    "order": r.order,
                    "text": r.text,
                    "supports": list[JsonValue](r.supports),
                }
                for r in live_sentences(project, d.draft_id)
            ],
        }
        for d in list_drafts(project)
    ]


def output_fingerprint(project: Project, stage_id: str) -> str:
    """The sha256 of the loop step's output as the platform reads it now."""
    stage = stage_id.split(":", 1)[0]
    output = _frame_output(project) if stage == "frame" else _write_output(project)
    return hashlib.sha256(canonical_json(output)).hexdigest()
