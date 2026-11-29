"""The conductor's review loop (plan 2026-11-28-review-loops): verdicts and replies, the rounds of
a loop step, its escapes, and what the conductor does after an escape at each tier."""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest

from factory.clock import FixedClock
from factory.config import Settings
from factory.errors import FactoryValidationError
from factory.events.envelope import Actor
from factory.events.reader import read_typed
from factory.model.levels import AutonomyLevel, Tier
from factory.model.review_loop import FindingInput, Reply
from factory.services import conductor, review_loop, runner
from factory.services.context import Project
from factory.services.project import init_project
from tests.helpers import SESSION


@dataclass(frozen=True)
class FStage:
    stage_id: str
    skill: str = "rf-x"
    caps: dict[str, int] = field(default_factory=dict)
    skipped: bool = False
    note: str = ""


@dataclass(frozen=True)
class FLimits:
    max_papers: int = 30
    max_minutes: int = 600
    max_runs: int = 40


@dataclass(frozen=True)
class FPlan:
    tier: Tier
    stages: tuple[FStage, ...]
    limits: FLimits | None = FLimits()


_REAL_FINGERPRINT = review_loop.fingerprint
_REAL_SEARCHED_NOTHING = conductor._searched_nothing


class Runs:
    """Stands for `runner.start_run`: starts nothing, every run completes."""

    def __init__(self) -> None:
        self.stages: list[str] = []
        self.prefaces: list[str | None] = []
        self.caps: list[int] = []
        self.ids = itertools.count(1)

    def start(
        self, project: Project, stage: str, *, unit_cap: int, preface: str | None = None
    ) -> str:
        self.stages.append(stage)
        self.prefaces.append(preface)
        self.caps.append(unit_cap)
        return project.ids.new("rnr")


def _idle(_p: Project, stage: str) -> dict[str, int]:
    return {stage: 0}


def _open(_p: Project, _s: str, _g: str) -> bool:
    return True


def _make(settings: Settings, clock: FixedClock, tier: str, level: str = "autonomous") -> Project:
    return init_project(
        settings, "demo", None, session=SESSION, clock=clock, tier=tier, autonomy_level=level
    )


def _plan(tier: Tier, *ids: str) -> FPlan:
    return FPlan(tier, tuple(FStage(i) for i in ids))


def _step(project: Project, runs: Runs, *, retry: bool = False) -> conductor.ConductorStatus:
    return conductor.advance(
        project,
        retry=retry,
        start_run=runs.start,
        pending=_idle,
        gate_closed=_open,
        reconcile=lambda _p: [],
    )


@pytest.fixture(autouse=True)
def _gather_searched(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake runner runs no search; the empty-gather pause is tested on its own."""
    monkeypatch.setattr(conductor, "_searched_nothing", lambda *_a: False)


@pytest.fixture(autouse=True)
def _complete(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every role run has ended complete by the next `advance`."""
    monkeypatch.setattr(runner, "run_outcome", lambda _p, _r: "complete")


@pytest.fixture(autouse=True)
def _fingerprints(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Each verdict sees a new output unless a test queues a fingerprint."""
    queued: list[str] = []
    fresh = (f"{n:064x}" for n in itertools.count(1))
    monkeypatch.setattr(
        review_loop, "fingerprint", lambda _p, _s: queued.pop(0) if queued else next(fresh)
    )
    yield queued


@pytest.fixture
def reviewer() -> Actor:
    return Actor(kind="agent", id="reviewer", user="obd", session="S" * 26,
                 model="claude-opus-5-5", skill="rf-review@1a2b3c4d")  # fmt: skip


@pytest.fixture
def proposer() -> Actor:
    return Actor(kind="agent", id="proposer", user="obd", session="P" * 26,
                 model="claude-opus-5-5", skill="rf-frame-conducted@1a2b3c4d")  # fmt: skip


def _blocking(text: str = "the queries miss RWKV", repeats: str | None = None) -> FindingInput:
    return FindingInput(severity="blocking", target="queries", text=text, repeats=repeats)


def _events(project: Project, kind: str) -> list[Any]:
    return read_typed(project.paths.events_dir, project.catalog, (kind,))


def _revise(project: Project, actor: Actor, *findings: FindingInput) -> None:
    review_loop.record_verdict(project, actor, "revise", findings or (_blocking(),), "checked")


def _reply_all(project: Project, actor: Actor) -> None:
    last = review_loop.review_view(project).verdicts[-1]
    review_loop.record_reply(
        project,
        actor,
        [Reply(finding_id=f.finding_id, action="addressed", note="added") for f in last.findings
         if f.severity == "blocking"],
    )  # fmt: skip


# --------------------------------------------------------------------------------- the roles


def test_a_loop_step_has_a_reviewer_and_no_gate_wait_at_brief(
    settings: Settings, clock: FixedClock
) -> None:
    project = _make(settings, clock, "brief")
    level = AutonomyLevel.AUTONOMOUS
    assert conductor.roles_of(project, "frame", level) == ("proposer", "verifier")
    assert conductor._policy_kinds(project, "frame") == {}  # no protocol gate binds a brief
    assert conductor._stage_of("frame", "verifier") == "review-frame"
    assert conductor._stage_of("write", "verifier") == "review-write"
    assert conductor._stage_of("gather", "verifier") == "conduct-verify"


def test_attended_has_no_loop(settings: Settings, clock: FixedClock) -> None:
    project = _make(settings, clock, "brief", level="attended")
    assert conductor.roles_of(project, "frame", AutonomyLevel.ATTENDED) == ("proposer",)


def test_the_frame_gates_still_bind_a_pilot(settings: Settings, clock: FixedClock) -> None:
    project = _make(settings, clock, "pilot")
    assert set(conductor._policy_kinds(project, "frame")) == {
        "protocol.ready",
        "protocol.press_confirm",
    }


# ------------------------------------------------------------------------------- the rounds


def test_accept_in_round_one_ends_the_loop_and_moves_on(
    settings: Settings, clock: FixedClock, reviewer: Actor
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame", "gather"))
    _step(project, runs)  # proposer
    status = _step(project, runs)  # reviewer
    assert status.role == "verifier" and runs.stages == ["frame", "review-frame"]
    review_loop.record_verdict(project, reviewer, "accept", [], "faithful to the goal")
    status = _step(project, runs)
    assert runs.stages[-1] == "gather"
    ended = [e.payload for e in _events(project, "conductor.review_ended")]
    assert ended == [
        {
            "conductor_id": ended[0]["conductor_id"],
            "step": 0,
            "stage_id": "frame",
            "outcome": "accepted",
            "reason": "accepted",
            "rounds": 1,
            "open_findings": [],
        }
    ]


def test_revise_runs_the_proposer_again_then_a_new_reviewer(
    settings: Settings, clock: FixedClock, reviewer: Actor, proposer: Actor
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame", "gather"))
    _step(project, runs)
    _step(project, runs)
    _revise(project, reviewer)
    status = _step(project, runs)
    assert status.role == "proposer" and runs.stages == ["frame", "review-frame", "frame"]
    _reply_all(project, proposer)
    status = _step(project, runs)
    assert status.role == "verifier" and runs.stages[-1] == "review-frame"
    review_loop.record_verdict(project, reviewer, "accept", [], "RWKV added")
    _step(project, runs)
    assert runs.stages == ["frame", "review-frame", "frame", "review-frame", "gather"]
    view = [v.round for v in review_loop.verdicts(project, status.conductor_id or "", 0)]
    assert view == [1, 2]


def test_a_revision_run_is_told_its_findings(
    settings: Settings, clock: FixedClock, reviewer: Actor
) -> None:
    """Shakedown la-brief-8: the write proposer of round 2 never read the verdict and stopped on an
    empty slot queue; the conductor now states the revision and its findings in the prompt."""
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame", "gather"))
    _step(project, runs)
    _step(project, runs)
    minor = FindingInput(severity="minor", target="NG01", text="could be sharper")
    review_loop.record_verdict(project, reviewer, "revise", [_blocking(), minor], "two issues")
    _step(project, runs)
    assert runs.prefaces[:2] == [None, None]
    preface = runs.prefaces[2]
    assert preface is not None
    assert "round 2" in preface and "R1.F1" in preface and "R1.F2" in preface
    assert _blocking().text in preface and "could be sharper" in preface
    assert "review_reply" in preface and "empty" in preface


def test_findings_are_numbered_by_the_platform(
    settings: Settings, clock: FixedClock, reviewer: Actor
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame"))
    _step(project, runs)
    _step(project, runs)
    minor = FindingInput(severity="minor", target="NG01", text="could be sharper")
    recorded = review_loop.record_verdict(project, reviewer, "revise", [_blocking(), minor], "s")
    assert [f.finding_id for f in recorded.findings] == ["R1.F1", "R1.F2"]
    assert recorded.round == 1 and len(recorded.fingerprint) == 64


# ------------------------------------------------------------------------------ refusals


def test_a_verdict_outside_a_reviewer_run_is_refused(
    settings: Settings, clock: FixedClock, reviewer: Actor
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame"))
    _step(project, runs)  # the proposer's run is open
    with pytest.raises(FactoryValidationError, match="no reviewer run"):
        review_loop.record_verdict(project, reviewer, "accept", [], "s")
    assert _events(project, "review.verdict_recorded") == []


def test_one_verdict_per_reviewer_run(
    settings: Settings, clock: FixedClock, reviewer: Actor
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame"))
    _step(project, runs)
    _step(project, runs)
    _revise(project, reviewer)
    with pytest.raises(FactoryValidationError, match="already recorded"):
        review_loop.record_verdict(project, reviewer, "accept", [], "s")


@pytest.mark.parametrize(
    ("verdict", "findings"),
    [("accept", [FindingInput(severity="blocking", target="q", text="t")]), ("revise", [])],
)
def test_a_verdict_must_match_its_findings(
    settings: Settings, clock: FixedClock, reviewer: Actor, verdict: str, findings: list[Any]
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame"))
    _step(project, runs)
    _step(project, runs)
    with pytest.raises(FactoryValidationError):
        review_loop.record_verdict(
            project, reviewer, "accept" if verdict == "accept" else "revise", findings, "s"
        )
    assert _events(project, "review.verdict_recorded") == []


def test_repeats_must_name_an_earlier_finding(
    settings: Settings, clock: FixedClock, reviewer: Actor
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame"))
    _step(project, runs)
    _step(project, runs)
    with pytest.raises(FactoryValidationError, match="no earlier finding"):
        _revise(project, reviewer, _blocking(repeats="R1.F1"))


def test_a_reply_must_answer_every_blocking_finding(
    settings: Settings, clock: FixedClock, reviewer: Actor, proposer: Actor
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame"))
    _step(project, runs)
    _step(project, runs)
    _revise(project, reviewer, _blocking("a"), _blocking("b"))
    _step(project, runs)  # the proposer's revision
    one = [Reply(finding_id="R1.F1", action="addressed", note="done")]
    with pytest.raises(FactoryValidationError, match=r"unanswered: R1\.F2"):
        review_loop.record_reply(project, proposer, one)
    stray = [*one, Reply(finding_id="R1.F2", action="declined", note="n"),
             Reply(finding_id="R9.F1", action="declined", note="n")]  # fmt: skip
    with pytest.raises(FactoryValidationError, match="not findings of round 1"):
        review_loop.record_reply(project, proposer, stray)
    _reply_all(project, proposer)
    with pytest.raises(FactoryValidationError, match="already answered"):
        _reply_all(project, proposer)


def test_a_human_cannot_record_a_verdict(
    settings: Settings, clock: FixedClock, human: Actor
) -> None:
    project = _make(settings, clock, "brief")
    with pytest.raises(FactoryValidationError, match="only an agent"):
        review_loop.record_verdict(project, human, "accept", [], "s")


# ------------------------------------------------------------------------------- escapes


def _loop_to(
    project: Project, runs: Runs, reviewer: Actor, proposer: Actor, rounds: int,
    finding: Any = None,
) -> None:  # fmt: skip
    """Run `rounds` rounds that all say revise."""
    _step(project, runs)
    for n in range(1, rounds + 1):
        _step(project, runs)  # reviewer
        repeats = f"R{n - 1}.F1" if finding == "repeat" and n > 1 else None
        _revise(project, reviewer, _blocking(f"round {n}", repeats=repeats))
        if n < rounds:
            _step(project, runs)  # proposer revision
            _reply_all(project, proposer)


def test_the_loop_escapes_at_five_rounds_and_a_brief_goes_on(
    settings: Settings, clock: FixedClock, reviewer: Actor, proposer: Actor
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame", "gather"))
    _loop_to(project, runs, reviewer, proposer, review_loop.MAX_ROUNDS)
    status = _step(project, runs)
    assert status.state == "running" and runs.stages[-1] == "gather"
    assert runs.stages.count("review-frame") == 5
    ended = _events(project, "conductor.review_ended")[0].payload
    assert (ended["outcome"], ended["reason"], ended["open_findings"]) == (
        "escaped", "max-rounds", ["R5.F1"],
    )  # fmt: skip


def test_no_progress_ends_the_loop(
    settings: Settings, clock: FixedClock, reviewer: Actor, proposer: Actor
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame", "gather"))
    _loop_to(project, runs, reviewer, proposer, 2, finding="repeat")
    _step(project, runs)
    assert runs.stages[-1] == "gather"
    assert _events(project, "conductor.review_ended")[0].payload["reason"] == "no-progress"


def test_a_repeated_output_ends_the_loop(
    settings: Settings, clock: FixedClock, reviewer: Actor, proposer: Actor,
    _fingerprints: list[str],
) -> None:  # fmt: skip
    project = _make(settings, clock, "brief")
    runs = Runs()
    _fingerprints.extend(["a" * 64, "a" * 64])  # the revision changed nothing
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame", "gather"))
    _loop_to(project, runs, reviewer, proposer, 2)
    _step(project, runs)
    assert _events(project, "conductor.review_ended")[0].payload["reason"] == "repeat"


def test_an_escaped_loop_pauses_a_pilot_until_a_human_releases_it(
    settings: Settings, clock: FixedClock, reviewer: Actor, proposer: Actor, human: Actor
) -> None:
    project = _make(settings, clock, "pilot")
    runs = Runs()
    plan = FPlan(Tier.PILOT, (FStage("frame"), FStage("understand")), None)
    conductor.begin_conductor(project, plan)
    _loop_to(project, runs, reviewer, proposer, review_loop.MAX_ROUNDS)
    status = _step(project, runs)
    assert status.state == "paused" and status.reason == "review-disputed"
    assert runs.stages[-1] == "review-frame"
    with pytest.raises(FactoryValidationError, match="only a human"):
        review_loop.release(project, reviewer, "go")
    review_loop.release(project, human, "the findings are noted")
    status = _step(project, runs)
    assert status.state == "running" and runs.stages[-1] == "understand"


def test_a_reviewer_without_a_verdict_pauses_and_retry_runs_it_again(
    settings: Settings, clock: FixedClock, reviewer: Actor
) -> None:
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame", "gather"))
    _step(project, runs)
    _step(project, runs)  # the reviewer runs and ends with no verdict
    status = _step(project, runs)
    assert status.state == "paused" and status.reason == "review-missing"
    status = _step(project, runs, retry=True)
    assert status.role == "verifier" and runs.stages.count("review-frame") == 2
    review_loop.record_verdict(project, reviewer, "accept", [], "s")
    _step(project, runs)
    assert runs.stages[-1] == "gather"


def test_loop_end_is_computed_from_the_verdicts_alone() -> None:
    assert review_loop.loop_end([]) is None


# ------------------------------------------------------------------------ the output hash


def test_the_frame_fingerprint_is_stable(settings: Settings, clock: FixedClock) -> None:
    project = _make(settings, clock, "brief")
    first = _REAL_FINGERPRINT(project, "frame")
    assert first == _REAL_FINGERPRINT(project, "frame") and len(first) == 64
    assert _REAL_FINGERPRINT(project, "write") != first


def test_the_level_statement_names_the_findings_left_open(
    settings: Settings, clock: FixedClock, reviewer: Actor, proposer: Actor
) -> None:
    from factory.services.level_statement import level_statement

    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "frame", "gather"))
    _loop_to(project, runs, reviewer, proposer, review_loop.MAX_ROUNDS)
    _step(project, runs)
    lines = level_statement(project).lines
    assert (
        "agent review of frame: ended without agreement (max-rounds) after 5 rounds; blocking "
        "findings left open: R5.F1 (queries: round 5)" in lines
    )
    assert "protocol gates do not bind a brief review: no person confirmed the protocol" in lines


# ------------------------------------------------------------------- a blocked queue step


def test_a_queue_step_that_works_off_nothing_pauses_as_blocked(
    settings: Settings, clock: FixedClock
) -> None:
    """Shakedown la-brief-2: screening was refused (protocol not ready); the run ended with every
    record still pending and the conductor took the step as done."""
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "screen", "extract"))

    def busy(_p: Project, stage: str) -> dict[str, int]:
        return {stage: 2359}

    def step(retry: bool = False) -> conductor.ConductorStatus:
        return conductor.advance(project, retry=retry, start_run=runs.start, pending=busy,
                                 gate_closed=_open, reconcile=lambda _p: [])  # fmt: skip

    step()
    status = step()
    assert status.state == "paused" and status.reason == "blocked"
    assert runs.stages == ["screen"]
    status = step(retry=True)
    assert status.state == "running" and runs.stages == ["screen", "screen"]


def test_a_gather_that_ran_no_search_pauses_as_blocked(
    settings: Settings, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Shakedown la-brief-3: the planned arXiv query had a filter arXiv refuses; gather stopped
    before any search and the conductor took the step as done."""
    monkeypatch.setattr(conductor, "_searched_nothing", _REAL_SEARCHED_NOTHING)
    project = _make(settings, clock, "brief")
    runs = Runs()
    conductor.begin_conductor(project, _plan(Tier.BRIEF, "gather", "screen"))
    _step(project, runs)
    status = _step(project, runs)
    assert status.state == "paused" and status.reason == "blocked"
    assert runs.stages == ["gather"]
