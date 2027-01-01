"""Domain models and heading/word-budget helpers for templates and guidelines."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

MAX_GUIDELINE_WORDS = 300
FOLDER = "docs/templates/"
FILE_IN_FOLDER = re.compile(r"docs/templates/(?:[\w -][\w. -]*/)*[\w -][\w. -]*\.md")
ALLOWED_TEMPLATE_KINDS: frozenset[str] = frozenset(
    {
        "decision_record",
        "spec",
        "handover",
        "report",
        "bug_report",
        "review_notes",
        "diagram",
        "guide",
        "other",
    }
)
_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")


@dataclass(frozen=True, slots=True)
class Template:
    """A reusable Markdown template for an artifact kind."""

    id: str
    project_id: str
    name: str
    kind: str
    text: str
    must_have: tuple[str, ...]
    used: int
    lives_in: str


@dataclass(frozen=True, slots=True)
class Guideline:
    """A short rule shown to agents for a given kind of work."""

    id: str
    project_id: str
    name: str
    text: str
    given_when: str


DEFAULT_TEMPLATES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "Decision record",
        "decision_record",
        "# Title\n\n## Context\n\n## Decision\n\n## Consequences\n",
        ("Context", "Decision", "Consequences"),
    ),
    (
        "Spec",
        "spec",
        "# Title\n\n## Goal\n\n## Design\n\n## Risks\n",
        ("Goal", "Design", "Risks"),
    ),
    (
        "Handover",
        "handover",
        "# Handover\n\n## Done\n\n## Next steps\n\n## Open questions\n",
        ("Done", "Next steps", "Open questions"),
    ),
    (
        "Run report",
        "report",
        "# Run report\n\n## Setup\n\n## Results\n\n## Limits\n",
        ("Setup", "Results", "Limits"),
    ),
    (
        "Bug report",
        "bug_report",
        "# Bug report\n\n## Steps to reproduce\n\n## Expected\n\n## Actual\n",
        ("Steps to reproduce", "Expected", "Actual"),
    ),
    (
        "Review notes",
        "review_notes",
        "# Review notes\n\n## Summary\n\n## Checks run\n\n## Not tested\n",
        ("Summary", "Checks run", "Not tested"),
    ),
)


def missing_headings(content: str, must_have: Sequence[str]) -> list[str]:
    """Return required headings not present in content. Never modifies content."""
    found: set[str] = set()
    for line in content.splitlines():
        match = _HEADING_RE.match(line)
        if match:
            found.add(match.group(1).strip().lower())
    return [heading for heading in must_have if heading.strip().lower() not in found]


def select_guidelines_within_budget(
    items: Sequence[Guideline], max_words: int = MAX_GUIDELINE_WORDS
) -> tuple[list[Guideline], bool]:
    """Return guidelines fitting within max_words, plus whether any were omitted."""
    chosen: list[Guideline] = []
    words_used = 0
    truncated = False
    for item in items:
        count = len(item.text.split())
        if words_used + count > max_words:
            truncated = True
            continue
        chosen.append(item)
        words_used += count
    return chosen, truncated
