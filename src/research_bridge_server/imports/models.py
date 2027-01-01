"""Domain models for backlog and GitHub issue imports."""

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum


class MilestoneMode(StrEnum):
    """How GitHub or file milestones map into the project."""

    NONE = "none"
    SPRINT = "sprint"
    EPIC = "epic"


NO_CHECKS_IN_FILE = "Imported check"
NO_CHECKS_FROM_GITHUB = "Imported from GitHub issue"
PLACEHOLDER_CHECKS = ((NO_CHECKS_IN_FILE,), (NO_CHECKS_FROM_GITHUB,))


@dataclass(frozen=True, slots=True)
class ImportRow:
    """One parsed ticket candidate from Markdown, CSV or GitHub."""

    source_key: str
    title: str
    description: str
    side: str
    checks: tuple[str, ...]
    milestone: str | None
    line: int

    def content_hash(self) -> str:
        """Stable SHA-256 fingerprint for detecting source changes on repeat import."""
        payload = json.dumps(
            {
                "title": self.title,
                "description": self.description,
                "side": self.side,
                "checks": list(self.checks),
                "milestone": self.milestone or "",
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ImportProblem:
    """A parse error with its source line number."""

    line: int
    message: str


@dataclass(frozen=True, slots=True)
class ImportPreview:
    """Classified preview saved before the person confirms."""

    id: str
    project_id: str
    source: str
    milestone_mode: MilestoneMode
    new: tuple[ImportRow, ...]
    changed: tuple[ImportRow, ...]
    already_here: tuple[ImportRow, ...]
    possible_duplicates: tuple[ImportRow, ...]
    problems: tuple[ImportProblem, ...]
    snapshot_ticket_count: int
    status: str
