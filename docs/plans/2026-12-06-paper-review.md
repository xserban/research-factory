# Plan — paper review engine v1 (slice R, plans R-A, R-B, R-D, R-E core)

Spec: [slice-R-paper-review.md](../specs/slice-R-paper-review.md) (draft; the researcher's instruction of 2026-12-06 was to build it autonomously, so the recommended rulings stand until revised). Backlog: IDEA-145. Branch `paper-review`, worktree `../rf-paper-review`. No merge, no push. Tests are written test-first but **not run** (researcher's instruction 2026-12-06; CI runs them). Locally: mypy and ruff only.

## Design note (events and names)
Prefix `paper_review.` for events, `paperreview_` for MCP tools, `factory paperreview` for the CLI, skill `rf-paper-review`. The names `review_*` belong to human review decisions and are not touched.

Events (all payloads StrictModel, ids ULID-based; none holds manuscript text, only ids, ordinals, offsets, hashes and bounded agent prose):
- `paper_review.opened` — `run_id` (`prv_…`), `manuscript_id`, `mode` (own|student|referee), `confidential` (bool), `horizon` (date string). One run per manuscript at a time is not required.
- `paper_review.segmented` — `run_id`, segments: list of `{segment_id (`prs_…`), start, end (character offsets into the converted manuscript text), tier (light|standard|deep), label (≤80 chars)}`. The service computes `covered` and `gaps` over the body and stores them in the event.
- `paper_review.finding` — `finding_id` (`prf_…`), `run_id`, `segment_id`, `kind`, `severity`, `quote_span` (start, end offsets, verified by the service), `rationale` (≤1200 chars), `fix` (≤600 chars or null). A rationale or fix echoing ≥ `MIN_ECHO` characters of the manuscript is refused (reuse `refuse_echo`).
- `paper_review.synthesized` — `run_id`, list of actions `{finding_id, action (keep|merge|drop), into (finding_id|null), severity (new|null), rationale}`. The service validates ids and that a merge target is kept.
- Tasks: kind `paper_review_segment`, content = ids and tier; one task per (segment, pass), passes from the tier (light 1, standard 1, deep 2).

Projection tables (own module `index/paper_reviews.py`, as `index/manuscripts.py`): `paper_runs`, `paper_segments`, `paper_findings`, `paper_synthesis`. Bump `PROJECTION_VERSION` by one from the value found.

## Tasks (atomic, in order; each ends with mypy and ruff clean on touched files)
1. **R-A model and fold.** `model/paper_reviews.py` (events, enums, id regexes, bounds), catalog registration, `index/paper_reviews.py` fold and tables, module declaration beside `services/modules/manuscripts.py`, projection version bump. Tests: model validation, fold of each event, replay equality.
2. **R-A service: open and segment.** `services/paper_reviews.py`: `open_run` (manuscript exists; confidential mode flag), `record_segmentation` (agent session with skill `rf-paper-review`; offsets inside the body; computes coverage and gaps; refuses empty or out-of-range). Creates the segment tasks. Tests: refusals write nothing; coverage numbers.
3. **R-B service: findings.** `paperreview_next` (lease a segment task, ids and offsets only), `paperreview_read` (serve the segment text and, on request, the full manuscript, as data), `paperreview_record` (verify the quote span lies in the manuscript and inside the leased segment; refuse echo; one task completed per pass). Tests: span outside segment refused; echo refused; nothing written on refusal.
4. **R-D service: synthesis and report.** `paperreview_synthesis_record` (independent session: not a reviewer of the run; refuse otherwise), `paper_report` derived builder: findings by severity and location after applying synthesis; a coverage block (segments, passes done and open, findings kept, merged, dropped); no score; byte-identical for the same log (R-132). Tests: determinism; merge and drop keep the events.
5. **R-C glue (grounding, reuse only).** `paper_report` includes, per run, the counts of the manuscript's `manuscript_verify` verdicts and unresolved citations read from existing tables; no new event. Test: counts equal the tables'.
6. **Wiring.** MCP tools (`paperreview_next`, `paperreview_read`, `paperreview_record`, `paperreview_segment_record`, `paperreview_synthesis_record`, `paperreview_report`), CLI `factory paperreview open|status|report`, `check` rule (a run with open tasks or a finding without a segment is reported), skill `rf-paper-review` (segmenter, reviewer and synthesiser roles, each saying what it must not do: no verdict, no score, no text copying). Regenerate `docs/MAP.md` with `scripts/gen_map.py`.
7. **Confidentiality.** A `confidential` run's counts only appear in hub and feed read models. Test at the service that lists runs for the hub.

Out of this plan: hub page (R-E full), measurement (R-F), novelty and baseline queries, ingest hidden-text flags (R-144) — recorded as follow-up rows in the backlog entry.
