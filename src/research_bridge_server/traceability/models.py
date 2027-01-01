"""Links, allowed pairs, and trace steps."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from research_bridge_server.traceability.exceptions import LinkPairRefused


class RecordKind(StrEnum):
    """Every kind of record that can participate in links."""

    QUESTION = "question"
    HYPOTHESIS = "hypothesis"
    DECISION = "decision"
    PAPER = "paper"
    EXPERIMENT = "experiment"
    RUN = "run"
    CLAIM = "claim"
    TICKET = "ticket"
    EPIC = "epic"
    ARTIFACT = "artifact"
    SECTION = "section"
    IDEA = "idea"
    COURSE = "course"


ENGINEERING_KINDS: frozenset[RecordKind] = frozenset(
    {RecordKind.TICKET, RecordKind.EPIC, RecordKind.ARTIFACT}
)

# One list in code says which (from_kind, to_kind) pairs are allowed.
# Later areas extend this list with allow_pair().
ALLOWED_PAIRS: set[tuple[RecordKind, RecordKind]] = {
    (RecordKind.QUESTION, RecordKind.HYPOTHESIS),
    (RecordKind.QUESTION, RecordKind.DECISION),
    (RecordKind.QUESTION, RecordKind.PAPER),
    (RecordKind.QUESTION, RecordKind.TICKET),
    (RecordKind.HYPOTHESIS, RecordKind.DECISION),
    (RecordKind.HYPOTHESIS, RecordKind.PAPER),
    (RecordKind.HYPOTHESIS, RecordKind.TICKET),
    (RecordKind.PAPER, RecordKind.DECISION),
    (RecordKind.PAPER, RecordKind.TICKET),
    (RecordKind.DECISION, RecordKind.TICKET),
    (RecordKind.TICKET, RecordKind.CLAIM),
    (RecordKind.TICKET, RecordKind.EXPERIMENT),
    (RecordKind.PAPER, RecordKind.EXPERIMENT),
    (RecordKind.DECISION, RecordKind.EXPERIMENT),
    (RecordKind.EXPERIMENT, RecordKind.DECISION),
    (RecordKind.EXPERIMENT, RecordKind.CLAIM),
    (RecordKind.QUESTION, RecordKind.CLAIM),
    (RecordKind.PAPER, RecordKind.CLAIM),
    (RecordKind.RUN, RecordKind.CLAIM),
    (RecordKind.CLAIM, RecordKind.SECTION),
}

TRACE_STEPS: tuple[str, ...] = (
    "question",
    "paper",
    "evidence",
    "decision",
    "experiment",
    "ticket",
    "agent_work",
    "run",
    "claim",
    "section",
)


def allow_pair(from_kind: RecordKind, to_kind: RecordKind) -> None:
    """Allow linking from_kind to to_kind."""
    ALLOWED_PAIRS.add((from_kind, to_kind))


def is_pair_allowed(from_kind: RecordKind, to_kind: RecordKind) -> bool:
    """Return True if this pair of kinds may be linked."""
    return (from_kind, to_kind) in ALLOWED_PAIRS


def require_pair_allowed(from_kind: RecordKind, to_kind: RecordKind) -> None:
    """Raise LinkPairRefused if the pair is not allowed."""
    if not is_pair_allowed(from_kind, to_kind):
        raise LinkPairRefused(f"Linking {from_kind.value} to {to_kind.value} is not allowed.")


def is_research_link(from_kind: RecordKind, to_kind: RecordKind) -> bool:
    """Return True if either end belongs to the research side."""
    return from_kind not in ENGINEERING_KINDS or to_kind not in ENGINEERING_KINDS


@dataclass(frozen=True, slots=True)
class RecordSummary:
    """Short view of a linked record returned by its area's resolver."""

    id: str
    project_id: str
    title: str
    state: str | None


@dataclass(frozen=True, slots=True)
class Link:
    """One stored link between two records in the same project."""

    id: str
    project_id: str
    from_kind: RecordKind
    from_id: str
    to_kind: RecordKind
    to_id: str
    meaning: str
    created_by: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class LinkItem:
    """One entry shown in a record's link group."""

    link_id: str | None
    """None when a field of one record names the other. Change that field to remove it."""
    id: str
    title: str
    state: str | None
    direction: str


@dataclass(frozen=True, slots=True)
class LinkGroup:
    """Linked items grouped by record kind."""

    kind: RecordKind
    items: tuple[LinkItem, ...]


@dataclass(frozen=True, slots=True)
class TraceItem:
    """One record found at a step of a trace."""

    id: str
    kind: str
    title: str
    state: str | None
    extended: bool
    """True when the record is neither before nor after the traced one, only joined to it."""


@dataclass(frozen=True, slots=True)
class TraceStep:
    """One step in the full research-to-paper trace."""

    step: str
    status: str
    items: tuple[TraceItem, ...]
