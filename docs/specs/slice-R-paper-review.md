# Slice R — Paper review engine

Status: **Draft** (2026-12-06), not accepted. Built, untested (2026-12-06): plans R-A to R-D, the wiring of R-E (CLI, MCP, check) and, in pipeline steps 1, 3 and 5 and ruling 6, ingest flags with human confirmation (`paper_review.confirmed`, R-144), the tier override (`paper_review.tier_set`), derived `reference` findings and the parse-problem line (`none recorded`: the manuscript service records no parse problems). Also built, untested (2026-12-06): the grounding lookup for novelty and missing baselines (`paperreview_ground`, event `paper_review.grounded`, the report's `grounding` terms, ruling 7). Open: hub page, measurement (R-F), graph-based novelty queries. Backlog: IDEA-145. Rulings below are recommendations awaiting the researcher's confirmation. Decision numbers are not yet assigned.

Builds on [00-system.md](00-system.md), [slice-7b-views-writing.md](slice-7b-views-writing.md) (external manuscripts, sentence verification, plan W-C), slices 1, 3a and the corpus search. Must satisfy [01-rigour.md](01-rigour.md) R-01, R-02, R-04, R-05, R-131 and the requirements proposed here.

## Goal
Given a manuscript, produce a review report of located, quoted, severity-graded findings with suggested fixes, in three modes:
- **own**: the researcher's draft, before submission;
- **student**: a student's draft; the report is written to be passed on, so each finding carries a plain explanation and a fix;
- **referee**: a paper the researcher is asked to review; the report is notes for the researcher, who writes the verdict.

Out of scope for v1: checking mathematical proofs, scoring or ranking papers, any accept or reject recommendation, any model call by the platform.

## Background
Deep Review (Google Research, 2026; arXiv 2606.28277) segments a paper, allocates reasoning effort by segment, runs one reviewer per segment in parallel with the full paper as context, then merges and grounds the findings by search. Its stated lessons: repeated single passes raise recall and destroy precision; grounding and de-duplication in a synthesis step restore it; the tool is used by authors, apart from official review. Its reported limits: wrongly flagging correct text, outdated knowledge, PDF parsing errors, no published precision. Other systems (ScholarPeer, DeepReviewer, AI Scientist reviewer) differ in grounding (web search, fine-tuning, templates). Hidden-text prompt injection into LLM reviewers is documented.

## Pipeline (one manuscript, one `review_run`)
1. **Ingest.** The manuscript is added through the existing manuscript service (converted to canonical Markdown by decision 49's converters, stored in the library by hash). The platform lists parse problems (unconverted pages, missing figures, tables) and flags hidden or instruction-like text.
2. **Segment.** A Claude session proposes segments (thematic, may overlap) as character ranges. The platform checks that the union covers every character of the body and records the coverage; gaps are listed, not repaired.
3. **Budget.** Each segment gets a tier (`light`, `standard`, `deep`) proposed by the segmenter; the researcher may override. The tier sets how many independent reviewer passes the segment gets (1, 1, 2).
4. **Review.** A reviewer session leases a segment as a task, reads it with the full manuscript available, and records findings. A finding has: kind, severity, quoted span, rationale, suggested fix. The platform verifies the quoted span against the manuscript text and rejects the finding otherwise (nothing written).
5. **Ground.** Three deterministic-plus-agent checks, each recording its result as findings or as a coverage statement:
   - citations: the sentence-against-source verification of `manuscript_verify` (verdicts supported, partial, unsupported, contradicted, overstated);
   - references: each reference resolved through the references service; unresolved ones are findings of kind `reference`, never dropped;
   - novelty and baselines: corpus and graph queries for works the manuscript does not cite that match its task and method terms. Absence from the corpus is reported as "not in this corpus", never as "does not exist" (see IDEA-144).
6. **Synthesise.** A synthesis session proposes merges (same issue found by several passes), severity changes and drops, each with a rationale. The platform applies span-overlap de-duplication, computes the counts, and keeps every proposed, merged and dropped finding in the events.
7. **Report.** Findings by severity and by location, plus a coverage block (segments reviewed, passes per segment, citations checked, references resolved, parse problems, what was not checked). No score. The report is a derived builder output (R-132), rendered to stdout or a chosen path, never into `projects/<slug>/`.

## Finding kinds
`experimental-design`, `unsupported-claim`, `citation`, `reference`, `missing-baseline`, `novelty`, `statistics`, `reproducibility`, `clarity`, `consistency` (numbers, notation, claims across sections), `other`. Severity: `critical`, `major`, `minor`. Kind and severity are written by the agent; counts are computed.

## Rulings (recommendations)
1. **Own slice, reusing slice 7b.** Slice R reuses manuscript storage, segmentation of sentences, citation resolution and `manuscript_verify`; it adds `review_run`, `review_segment`, `review_finding` and `review_synthesis` events. The `review_*` event and tool names clash with the existing human review decisions (`review_list`, `review_decide`); the new names use the prefix `paperreview_` in tools and `paper_review.*` in events. A design note precedes any event type (CLAUDE.md).
2. **Mode is a property of the run.** `own`, `student`, `referee` change only report wording and the access rule (ruling 3); the pipeline is identical.
3. **Confidentiality.** A run belongs to one project. Student and referee manuscripts live in a project marked `confidential`; their text, findings and works never enter another project's corpus, the cross-project feed or suggestions, or a shared hub page. Referee-mode reports carry a fixed reminder that the manuscript is confidential. The hub shows only counts for such projects unless the researcher opts in. *Deviation in v1:* confidentiality is a per-run flag (`paper_review.opened.confidential`), not a project mark; student and referee runs are confidential by default and `factory paperreview open --not-confidential` is refused for them unless `--force-shared` is given.
4. **Independence.** The synthesis session is not a reviewer session of the same run; a ground-check verifier did not write the sentence it checks (R-131).
5. **No verdict.** No field, tool or report line carries accept, reject or a score. In referee mode the researcher records their own summary, which the platform stores as the researcher's text with actor `human`.
6. **Injection.** Manuscript text reaches agents only through read tools, framed as data. Ingest flags white or hidden text, zero-size text and instruction-like strings; a flagged manuscript requires the researcher's confirmation before any agent session reads it.
7. **Time.** Each run records the date and the corpus horizon (latest search date per source); novelty findings state that later work is absent.
8. **Measurement before claims.** Reviewer quality is measured: (a) a gold set of papers with known errors (SPOT, retraction notices, errata, the researcher's own past reviews); (b) a human-rated sample of findings (true, trivial, false), giving precision per kind and severity; (c) agreement across independent passes on the same segment. The first report of the engine states these figures or states that they are not yet measured.

## Proposed requirements
| ID | Requirement | Applies |
|---|---|---|
| R-140 | **Quoted findings.** Every finding quotes a span that the platform verified against the manuscript text; a finding without a verified span is rejected at the boundary | all |
| R-141 | **No verdicts.** The engine outputs findings and coverage; it outputs no score, ranking or accept or reject recommendation | all |
| R-142 | **Recorded coverage.** A report states what was reviewed and what was not (segments, passes, citations checked, references resolved, parse problems), computed from events | all |
| R-143 | **Confidential manuscripts.** Text and findings of a confidential project do not leave it | all |
| R-144 | **Manuscript text is data.** Hidden or instruction-like text is flagged at ingest and needs human confirmation before agents read the manuscript | all |
| R-145 | **Measured precision.** A quality claim about the engine cites a human-rated sample or a gold set | all |

## Plans (proposed order)
| Plan | Content | Depends on |
|---|---|---|
| R-A | `review_run` and segment events, coverage check, ingest flags, confidential project mark | W-C |
| R-B | finding model, `paperreview_next` and `_record`, span verification, skill `rf-paper-review` | R-A |
| R-C | grounding: citations (reuse), references, novelty and baseline queries | R-B, G1 |
| R-D | synthesis and the derived report, `check`, `trace` | R-B |
| R-E | hub page, CLI `factory paperreview ...`, wording per mode | R-D |
| R-F | measurement: gold set, rated sample, agreement | R-D |

Each plan is test-first; local runs are mypy, ruff and the new test file only.

## Open for the researcher
1. Student-work handling: confidential project per student, or one project per course?
2. Gold set: which known-error papers, and does the researcher have past reviews to rate against?
3. Whether the first run is on the researcher's own draft (lowest stakes) before any student or referee manuscript.
