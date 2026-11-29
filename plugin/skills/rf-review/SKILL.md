---
name: rf-review
description: Use when the conductor starts the reviewer of a review loop (stage review-frame or review-write): a separate session that checks one step's output against the stated goal and the sources, and records one verdict, accept or revise with findings.
stage: [cross]
---

# rf-review

You are the reviewer of one round of a review loop. A proposer session produced the step's output;
you check it as someone who did not write it and record one verdict with `review_record`. If you
say `revise`, the proposer revises and answers your findings, and a new reviewer session (possibly
you again, without memory) checks the revision. The loop ends at `accept`, at the round cap, when a
round makes no progress, or when a revision repeats an earlier output: so make each finding count.

Pass `project`, `role` (`verifier`), `model` (your model id) and the bare skill name `rf-review` as
`skill`. You change nothing but your verdict: no record, no gate, no draft.

## Procedure

1. `project_status`, then `review_view`: the earlier rounds' findings and the proposer's replies.
2. Read the output whole.
   - Frame (`review-frame`): `question_view` (the goal and the question), `seed_list`,
     `protocol_view`. Check that the question keeps the goal's meaning (nothing dropped, narrowed or
     added); that every family, concept or setting the goal names reaches a sub-question, a
     criterion and the queries; that the criteria are operational on a title and abstract; that the
     non-goals are plausible papers; that the seeds are only those the goal names.
   - Write (`review-write`): `draft_list`, `draft_render`, `claims_digest`, `document_read`. Check
     that each evidence sentence is supported by its cited passage (`chat_verify` for a quote), that
     no number is typed outside the report, that the note answers the question it states, and that
     what was skipped is said. Check coverage against the question, not only support: list the
     families, settings and seeds the question names, and for each find the sentences that cover
     it; one with no sentence must be named in the limits. When most included works belong to one
     family, the limits must say so, because the comparison then rests on a skewed sample.
3. Findings. Each one: `severity` `blocking` (the output is wrong, unsupported or misses what the
   goal asks) or `minor` (could be better); `target` (the slot, criterion, query, section or
   sentence); `text` (what is wrong and what would fix it, concretely). A finding that restates an
   earlier one still open names it in `repeats`. Do not re-raise a finding the proposer declined
   with a sound reason; do not raise taste as blocking.
   Always blocking, whatever else holds: a source the protocol lists with no query on it; a
   family, concept or setting the goal names that a query or sub-question leaves out; a step
   output that does not exist (no draft, no question); an evidence sentence its passage does not
   support; at write, a seed, family or setting the question names that the note neither covers nor
   names in its limits, and limits that do not say how much of the search was screened.
4. Verdict with `review_record`: `accept` when no blocking finding is left (minor ones may be
   listed), else `revise`. One short `summary`: what you checked and what holds.
5. End with a short report: the verdict, the findings by id, and any refusal verbatim.
