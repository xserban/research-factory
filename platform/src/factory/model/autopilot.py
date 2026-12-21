"""Payloads of the autopilot's factory-scope events (decisions 175 and 176).

Invariants:
- `AutopilotConfigured` is a full setting, not a patch: the latest event wins. `projects` are
  sorted, unique slugs; the caps are bounded here, and the service also checks that each project
  exists and is eligible.
- `AutopilotDigestRecorded` names the digest by blob hash and carries only counts.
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
