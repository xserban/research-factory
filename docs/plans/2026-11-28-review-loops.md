# Plan: review loops in the conductor, and a conducted frame

Date: 2026-11-28. Branch `review-loops`. Scope: slice 9 (tiers and autonomy), conductor C8.

## Why

The first live tier run (living-syllabus shakedown `la-brief`, tier brief, autonomous) stopped in
its first step. Four causes, all in the conducted frame:

1. The `frame` stage runs `rf-frame`, an interactive skill (interview, quote back, wait for the
   researcher), while the conducted prompt says nobody answers. Its allow-list also lacks the
   reads the skill calls (`briefing_get`, `decision_list`).
2. No tool records the tier's protocol template (`ProtocolTemplate.instantiate` is called only
   in tests), so a frame session must write a full `ProtocolSpec` by hand.
3. At brief and deep the conductor waits after frame on two human gates, `protocol.ready` and
   `protocol.press_confirm` (the second is declared by no module, so it never closes), although
   `rf-brief` says no protocol gate binds in those tiers.
4. The prompt ends a run on any refusal, a refused read included.

A fifth (a finished CLI-started run was never closed) is fixed in PR #80.

The researcher also asked that judged outputs be checked by a second session and revised, in a
loop with escapes, rather than in one pass.

## Design

### Review loop (steps `frame` and `write`)

At `supervised` and `autonomous`, a loop step has the roles proposer, verifier and, when an agent
may close one of its gates, auditor. The verifier of a loop step is a reviewer session (stage
`review-frame` or `review-write`, skill `rf-review`) that records one verdict per round with
`review_record`: `accept`, or `revise` with findings. Each finding has a severity (`blocking` or
`minor`), a target, a text, and optionally the id of an earlier finding it repeats. The platform
numbers rounds and findings (`R2.F1`) and fingerprints the step's output when the verdict is
recorded (frame: question, protocol and seeds; write: the drafts). On `revise` the proposer runs
again; it reads the findings with `review_view` and answers each blocking one with `review_reply`
(`addressed` or `declined`, with a note) before the reviewer runs again.

The loop ends, computed from the log, when:

- the verdict is `accept` (outcome `accepted`);
- round 5 is reached (`max-rounds`);
- every blocking finding of a round repeats a blocking finding of the round before and there are
  no fewer of them (`no-progress`);
- the output's fingerprint equals that of an earlier round (`repeat`: unchanged or reverted);
- the run or time budget is spent (the conductor's existing budget pause).

A loop that ends with blocking findings still open continues at tiers brief and deep, and the
conductor records `conductor.review_ended` with the open finding ids; the evidence note lists
them. At other tiers it pauses with reason `review-disputed`. A reviewer run that records no
verdict pauses with `review-missing`; `advance --retry` runs the reviewer again.

Bulk steps (screen, extract) keep their sampled second pass and audit: a loop per record would
cost much and add little. The develop step keeps its own lead/drafter/critic sessions; moving it
onto this loop is a follow-up.

### Conducted frame

- Stage `frame` runs skill `rf-frame-conducted`: record the stated goal verbatim as `raw_goal`,
  fill the question from it (unknowns as open slots), add the seeds the goal names, and record the
  tier's protocol with `protocol_from_template`. No interview and no decisions: they are optional
  at `exploratory` and a conducted session has no researcher.
- `protocol_from_template` (new tool): the agent gives criteria and the planned queries; the
  platform instantiates the tier's template (`ProtocolTemplate.instantiate`), enforcing its
  sources and queries per source, names the project's creator as reviewer of record, and records
  the protocol as a draft through `record_protocol`.
- At tiers brief and deep the frame step's protocol gates do not bind in the conductor
  (`TIER_UNBOUND_GATES`); the review loop stands in for them, and the note says so.

### Models

`frame`, `write`, `review-frame` and `review-write` run on Opus 5.5 (few, short, judged sessions).
Screening and extraction stay on Haiku. A reviewer of another model family (Gemini CLI as an MCP
client) needs a ruling on the rule that judgement comes from Claude: backlog.

### Prompt

A refused read is reported and the session continues; a refused write is reported and the
session stops.

## Events

- `review.verdict_recorded` (agent): conductor id, step, stage id, round, verdict, findings,
  fingerprint, summary.
- `review.reply_recorded` (agent): conductor id, step, round, replies.
- `conductor.review_ended` (system): conductor id, step, stage id, outcome, reason, rounds, open
  finding ids.

No projection table: the loop state is derived from the log, as the conductor's is.

## Tests (TDD)

Service: verdict and reply validation (only during the step's reviewer or proposer run, one per
round, `accept` without blocking findings, replies cover every blocking finding), round and
finding numbering, fingerprints. Conductor: accept after one round; revise then accept; each
escape; continue at brief, pause at pilot; missing verdict; frame gates unbound at brief.
Template tool: sources and per-source caps enforced; reviewer of record is the creator.
