"""Events of the headless runner (plan feed-hub H5, decision 119 item 4): `runner.*`.

A run is one outside `claude -p` process started by the platform for one stage (`screen`,
`extract`, `appraise`, `contributions`, `intuition` or `mine:<miner id>`) of one project. The
platform holds no key and calls no model API: it starts the executable the researcher installed,
with a strict MCP config and an allow-list of the stage's tools. Every judgement is written by that
process through MCP with the agent's own provenance. A pipeline (Process all) is one
`runner.pipeline_started` and `runner.pipeline_finished` pair naming its stage runs.

`runner.*` are system events. The service refuses a human or an
agent actor and the fold ignores a hand-written one, so a runner never records a human act.
Pure value types; written by `factory.services.runner`.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, SerializerFunctionWrapHandler, StringConstraints, model_serializer

from factory.model.base import StrictModel
from factory.model.identity import BLOB_REF_RE, ULID_RE
from factory.model.screening import NonBlank

RUNNER_RUN_ID_RE = rf"^rnr_{ULID_RE}$"

BlobRef = Annotated[str, StringConstraints(pattern=BLOB_REF_RE)]
RUNNER_PIPELINE_ID_RE = rf"^rpl_{ULID_RE}$"
STAGE_KEY_RE = (
    r"^(screen|extract|appraise|contributions|intuition|spar|ask"
    r"|frame|gather|acquire|write|understand|develop-lead|develop-draft|develop-critic|maintain"
    r"|screen-ft|extract-b|conduct-verify|conduct-audit|review-frame|review-write"
    r"|spar2-(?:search|read|against|for|critic|cover)"
    r"|mine:m-[a-z0-9]+(?:-[a-z0-9]+)*)$"
)
"""A stage key: a fixed stage, or `mine:<miner id>` (one stage per registered miner)."""

RunnerStage = Annotated[str, StringConstraints(pattern=STAGE_KEY_RE)]
RunnerOutcome = Literal["complete", "failed", "lost"]
PipelineOutcome = Literal["complete", "failed", "lost", "idle"]


class RunnerStarted(StrictModel):
    """The command is the argv with the prompt text replaced by a placeholder; it names paths
    only, never a secret. `counts_before` is the pending units per task kind of the stage."""

    run_id: str = Field(pattern=RUNNER_RUN_ID_RE)
    stage: RunnerStage
    model: NonBlank
    allowed_tools: tuple[NonBlank, ...] = Field(min_length=1)
    prompt_blob: BlobRef
    unit_cap: int = Field(ge=1)
    counts_before: dict[str, Annotated[int, Field(ge=0)]]
    command: tuple[str, ...] = Field(min_length=1)
    resumes: str | None = Field(default=None, pattern=RUNNER_RUN_ID_RE)
    """The earlier run this one resumes (plan restart-and-costs R2): a new run with the same
    prompt blob, tools and model. The earlier run's events are never edited."""
    adopted: bool = False
    """True for a driver started outside the runner and recorded afterwards (`adopt_driver`);
    `allowed_tools` is then what that driver really had. Absent in older events (False)."""
    exploratory: bool = False
    """True for a mine stage run whose miner use the protocol declares exploratory (IDEA-69): its
    version has no passed calibration and its rows carry no quality claim. Set at start from the
    declaration; absent in older events (False). Omitted from the dump when false, so a production
    run's event reads as it did before the field existed."""

    @model_serializer(mode="wrap")
    def _exploratory_only_when_true(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        out: dict[str, Any] = handler(self)
        if not self.exploratory:
            out.pop("exploratory", None)
        return out


class RunnerFinished(StrictModel):
    """`exit_status` is None when the process's status is unknown (`lost`, or it never started)."""

    run_id: str = Field(pattern=RUNNER_RUN_ID_RE)
    exit_status: int | None = None
    outcome: RunnerOutcome
    log_blob: BlobRef
    counts_after: dict[str, Annotated[int, Field(ge=0)]]


class PipelineStarted(StrictModel):
    """`stages` are the stage keys planned (applicable, with pending work, in order);
    `counts_before` is the pending units of each."""

    pipeline_id: str = Field(pattern=RUNNER_PIPELINE_ID_RE)
    stages: tuple[RunnerStage, ...]
    unit_cap: int = Field(ge=1)
    counts_before: dict[str, Annotated[int, Field(ge=0)]]
    resumes: str | None = Field(default=None, pattern=RUNNER_PIPELINE_ID_RE)
    """The earlier pipeline this one resumes (`stages` then start at the stage that did not
    finish)."""


class PipelineFinished(StrictModel):
    """`run_ids` are the stage runs started, in order. `outcome` is `complete` (every planned stage
    ran to a complete run), `failed` or `lost` (the first stage run that did not complete, or a
    refusal to start one, stopped the pipeline), `idle` (no stage had pending work). `reason` is
    plain text for a stop that is not a run's own outcome."""

    pipeline_id: str = Field(pattern=RUNNER_PIPELINE_ID_RE)
    outcome: PipelineOutcome
    run_ids: tuple[str, ...] = ()
    stopped_at: RunnerStage | None = None
    reason: str | None = None
