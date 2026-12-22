"""Action kinds of a `maintenance` decision item (slice 10, decision 174).

Invariants:
- The action kinds are a closed list; `mine:<miner id>` is the only open-ended one, and its id is a
  slug. `action_class` is total over valid kinds.
- `run` kinds start a runner stage, `deterministic` kinds are platform steps with no model, and
  `link` kinds are human acts: the autopilot never executes them, it only points the researcher
  to where the act is done (`feed-send` is performed by the hub as the human when the item is
  selected; the others are done on their own pages; `watch-full-replay` is one because
  `watch_run` refuses a full replay to any actor but a human).
- Pure: no I/O.
"""

from __future__ import annotations

import re
from typing import Final, Literal

ACTION_RE: Final = (
    r"^(screen-backlog|extract-new|references-new|feed-send|snowball-round|protocol-amend"
    r"|notice-assess|watch-full-replay|mine:m-[a-z0-9]+(-[a-z0-9]+)*)$"
)
_ACTION = re.compile(ACTION_RE)

ActionClass = Literal["run", "deterministic", "link"]

LINK_ONLY_KINDS: Final = frozenset(
    {"feed-send", "snowball-round", "protocol-amend", "notice-assess", "watch-full-replay"}
)
"""Human acts. Never started by the system; closed with outcome `linked`."""

DETERMINISTIC_KINDS: Final = frozenset({"references-new"})

EXECUTABLE_KINDS: Final = frozenset({"screen-backlog", "extract-new", "references-new"})
"""The fixed executable kinds; `mine:*` is executable too (see `is_executable`)."""


def is_valid_action(action: str) -> bool:
    return _ACTION.match(action) is not None


def action_class(action: str) -> ActionClass:
    """Raises ValueError for an action outside the closed list."""
    if not is_valid_action(action):
        raise ValueError(f"unknown action kind {action!r}")
    if action in LINK_ONLY_KINDS:
        return "link"
    if action in DETERMINISTIC_KINDS:
        return "deterministic"
    return "run"


def is_executable(action: str) -> bool:
    return action_class(action) != "link"


def runner_stage(action: str) -> str | None:
    """The runner stage a `run` action starts (`screen`, `extract`, `mine:<id>`), else None."""
    if action == "screen-backlog":
        return "screen"
    if action == "extract-new":
        return "extract"
    if action.startswith("mine:") and is_valid_action(action):
        return action
    return None


_LINK_PAGES: Final = {
    "protocol-amend": "protocol.html",  # the amendment is recorded from the protocol page
    "snowball-round": "protocol.html",  # a round is selected with the protocol (decision 158)
    "notice-assess": "living.html",  # the living-review page lists the notices to assess
    "watch-full-replay": "living.html",  # the watch plan and its cycles
}


def action_link(slug: str, action: str) -> str:
    """Where the researcher does a human-act item: the project hub page for it, or the factory
    feed for `feed-send` (normally already sent when the item was selected)."""
    if action == "feed-send":
        return "/feed/"
    page = _LINK_PAGES.get(action)
    return f"/p/{slug}/ui/{page}" if page else f"/p/{slug}/ui/"
