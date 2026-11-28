---
name: rf-frame-conducted
description: Use when the conductor starts the frame step of a project as a headless proposer run (stage frame): nobody answers, so the question, seeds and protocol are recorded from the researcher's stated goal alone. An interactive session with a researcher uses rf-frame.
stage: [frame]
---

# rf-frame-conducted

The conducted form of `rf-frame`. The researcher stated a goal when the project was created; you
turn it into a recorded question, the seeds it names and the tier's protocol. Nobody answers during
the run: no interview, no quote-back, no suggestion set. A reviewer session checks your output
against the goal afterwards and may send it back with findings (the review loop).

Pass `project`, `role` (`proposer`), `model` (your model id) and the bare skill name
`rf-frame-conducted` as `skill` to every mutating tool.

## Procedure

1. `project_status` (tier, rigour mode, stage) and `question_view`. The stated goal is the latest
   `goal`. If no goal was stated, stop and say so.
2. If `review_view` lists a `revise` verdict for this step, this run is a revision: read every
   finding, change only what the findings call for, then go to step 7.
3. Record the question with `question_record`: the goal verbatim as `raw_goal` (never edited), the
   scheme that fits (`TDMBM` for method and ML reviews), and the slots filled from the goal's own
   words. Anything the goal does not settle is an open slot with `resolve_in` naming the stage that
   will settle it; never guess. Sub-questions (`SQ1`, ...) for each distinct thing the goal asks,
   with ids. At least one non-goal (`NG01`) that passes the plausible-paper test: a paper a good
   query would return that the goal does not want. State in `rationale` that the question was
   recorded from the stated goal without an interview.
4. Seeds: add with `seed_add` only the works the goal names or lists. Never invent one.
5. Protocol: `protocol_from_template` with the criteria and the planned queries. The platform fills
   the rest from the tier's template and refuses queries it does not allow (the sources it names,
   at most its queries per source; `project_status` and the refusal say which).
   - Criteria: `IN01`, ... and `EX01`, ... each with `statement`, an operational `rule` a screener
     can apply to a title and abstract, `applies_at` (`title-abstract`, `full-text` or `either`)
     and `parent` (the slot, non-goal or sub-question it serves); an exclusion also takes a
     `priority` (1 is checked first). Cover every sub-question.
   - Queries: one `keyword` query per source per allowed slot, each covering every family or
     concept the goal names; a query that leaves one out is the first thing a reviewer flags.
6. Do not set the protocol ready, run a PRESS review, or record a decision: in a conducted brief or
   deep review those do not bind, and readiness is a human's act.
7. In a revision, answer every blocking finding with `review_reply`: `addressed` with what you
   changed, or `declined` with the reason (for example: the goal does not ask for it).
8. End with a short report: the question id, the seeds added, the protocol id and gaps, the
   replies, and any refusal verbatim.
