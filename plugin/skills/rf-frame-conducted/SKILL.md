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
   - Queries: one `keyword` query on **every** source the template names (up to its queries per
     source), each covering every family or concept the goal names; a source without a query, or
     a query that leaves a concept out, is a blocking finding.
   - Date window: when the goal names a start (a year, or a month), put it on each arXiv query as
     `filters: {"listed_since": "YYYY-MM-01"}` (the first day of the start). The window is a
     restriction of the review: say in the protocol's rationale why the goal sets it, as the goal
     states it. With no start in the goal, set no filter.
   - Include only what the goal asks about. When the goal compares methods or primitives, a paper
     that only applies an existing one to a task without changing or analysing it is excluded,
     unless the goal asks for applications.
   - At brief and deep the protocol is recorded ready (screening needs it). In a revision, call
     `protocol_from_template` again with the corrected criteria and queries, a `reason` naming
     the finding ids it answers, and `effects` (`loosened`, `tightened` or `clarified`) for each
     criterion whose text changed: it is recorded as an amendment.
6. Do not run a PRESS review or record a decision: in a conducted brief or deep review those do
   not bind.
7. In a revision, answer every blocking finding with `review_reply`: `addressed` with what you
   changed, or `declined` with the reason (for example: the goal does not ask for it).
8. End with a short report: the question id, the seeds added, the protocol id and gaps, the
   replies, and any refusal verbatim.
