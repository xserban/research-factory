"""Payloads of the autopilot's factory-scope events (decisions 175 and 176).

Invariants:
- `AutopilotConfigured` is a full setting, not a patch: the latest event wins. `projects` are
  sorted, unique slugs; the caps are bounded here, and the service also checks that each project
  exists and is eligible.
- `AutopilotDigestRecorded` names the digest by blob hash and carries only counts.
- `DailyDigest` is the recorded blob and the hub's payload: counts, titles and links only, never
  prose written by an agent. `top` holds at most `DIGEST_TOP` papers.
- The actor kinds (human for the setting, system for the digest) are enforced by the service and
  again by the fold.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Final, Self

from pydantic import Field, StringConstraints, field_validator, model_validator

from factory.model.base import StrictModel
from factory.model.identity import BLOB_REF_RE, SLUG_RE

MAX_DAILY_CAP_USD: Final = 100.0
MAX_SCREEN_CAP: Final = 200
"""Equal to `services.runner.MAX_UNIT_CAP`; a test pins the two together (the model cannot import
the service)."""

ProjectSlug = Annotated[str, StringConstraints(pattern=SLUG_RE, max_length=64)]


class AutopilotConfigured(StrictModel):
    enabled: bool
    projects: tuple[ProjectSlug, ...]
    daily_cap_usd: float = Field(gt=0, le=MAX_DAILY_CAP_USD)
    screen_cap_per_project: int = Field(ge=1, le=MAX_SCREEN_CAP)

    @model_validator(mode="after")
    def _sorted_unique(self) -> Self:
        if list(self.projects) != sorted(set(self.projects)):
            raise ValueError("projects must be sorted and unique")
        return self


class AutopilotDigestRecorded(StrictModel):
    cutoff: str
    blob: Annotated[str, StringConstraints(pattern=BLOB_REF_RE)]
    counts: dict[str, int]

    @field_validator("cutoff")
    @classmethod
    def _iso_time(cls, value: str) -> str:
        try:
            datetime.fromisoformat(value)
        except ValueError:
            raise ValueError("cutoff must be an ISO time") from None
        return value


DIGEST_TOP: Final = 5


class DigestPaper(StrictModel):
    title: str
    url: str | None
    score: float | None
    badges: tuple[str, ...]
    """Slugs of the projects whose core works the paper resembles, best score first."""


class DigestProject(StrictModel):
    slug: str
    new_candidates: int
    screened: int
    includes: int
    fulltexts: int
    waiting: int
    failed_runs: int


class DigestCost(StrictModel):
    spent_usd: float
    cap_usd: float
    unpriced_runs: int


class AutopilotBudget(StrictModel):
    """Today's agent spend against the daily cap (spec 5.2). `remaining_usd` is never negative;
    `exhausted` holds when it is 0. `unpriced_runs` names (`slug/run_id`) the runs of the day whose
    log reports no cost: they count as 0."""

    day: str
    cap_usd: float
    spent_usd: float
    remaining_usd: float
    exhausted: bool
    unpriced_runs: tuple[str, ...]


class ScreenTarget(StrictModel):
    """One active project with screening units pending (pass A) and the cap of its next run:
    the smaller of the pending count and the configured per-project screen cap."""

    slug: str
    pending: int = Field(ge=1)
    cap: int = Field(ge=1)


class DailyDigest(StrictModel):
    day: str
    cutoff: str
    since: str | None
    ranker_trained: bool
    top: tuple[DigestPaper, ...] = Field(max_length=DIGEST_TOP)
    projects: tuple[DigestProject, ...]
    cost: DigestCost


WEEKLY_TOP: Final = 10


class WeeklySummary(StrictModel):
    """The week rolled up from the recorded daily digests, and from nothing else."""

    week: str
    """ISO week, `YYYY-Www`, in local time."""
    start: str
    end: str
    days_covered: int
    days_missing: tuple[str, ...]
    """Local days of the week up to today with no recorded digest."""
    top: tuple[DigestPaper, ...] = Field(max_length=WEEKLY_TOP)
    projects: tuple[DigestProject, ...]
    """Active projects only; counts are sums over the week, `waiting` is the last digest's."""
    spent_usd: float
    """Sum over the days of the last digest's spend of that day."""
    cap_usd_per_day: float | None


class ProjectActivity(StrictModel):
    slug: str
    last_watch_cycle: str | None
    last_feed_fetch: str | None


class AutopilotStatus(StrictModel):
    enabled: bool
    projects: tuple[str, ...]
    daily_cap_usd: float
    screen_cap_per_project: int
    spent_usd: float
    unpriced_runs: int
    last_digest_cutoff: str | None
    heartbeat: dict[str, object] | None
    """The scheduled script's evidence file as read; absent -> None. Never state."""
    timers_installed: bool
    activity: tuple[ProjectActivity, ...]
