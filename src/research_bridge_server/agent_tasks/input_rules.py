"""Rules for what people and agents send about tasks."""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass

from research_bridge_server.agent_tasks.models import (
    MAX_ATTACHMENTS,
    MAX_COMMITS,
    MAX_ITEMS,
    MAX_NAME_LENGTH,
    MAX_TEXT_LENGTH,
    WorkReport,
)
from research_bridge_server.core.exceptions import InvalidInputError

_TICKET_KEY = re.compile(r"\b[A-Za-z]{2,5}-[0-9]+\b")
_BRANCH_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]|/(?![./]))*")


@dataclass(frozen=True, slots=True)
class NewTaskOptions:
    """Options when queueing one or more tickets for agents."""

    repository: str = ""
    branch: str = ""
    for_agent: str | None = None
    attachments: tuple[str, ...] = ()
    limits: dict[str, object] | None = None


def branch_from_title(title: str, task_id: str) -> str:
    """Make a branch name from a title. Ticket numbers mean nothing in Git, so they go."""
    without_keys = _TICKET_KEY.sub(" ", title)
    slug = re.sub(r"[^a-z0-9]+", "-", without_keys.lower()).strip("-")
    base = slug[:48].rstrip("-") or "task"
    return f"{base}-{task_id[:6]}"


def check_options(opts: NewTaskOptions) -> None:
    """Refuse a branch that is not a plain Git name, because agents run it in a command."""
    branch = opts.branch.strip()
    if branch and not _is_branch_name(branch):
        raise InvalidInputError(
            "The branch may hold letters, digits, dots, hyphens, underscores and single slashes."
        )
    if len(opts.attachments) > MAX_ATTACHMENTS:
        raise InvalidInputError(f"At most {MAX_ATTACHMENTS} attachments may be chosen.")
    if any(len(item) > MAX_NAME_LENGTH * 10 for item in opts.attachments):
        raise InvalidInputError("Each attachment must be at most 2,000 characters.")
    try:
        limits = json.dumps(opts.limits or {}, allow_nan=False)
    except ValueError as error:
        raise InvalidInputError("limits must hold only ordinary numbers and text.") from error
    if len(limits) > MAX_TEXT_LENGTH:
        raise InvalidInputError(f"limits must be at most {MAX_TEXT_LENGTH} characters.")


def _is_branch_name(branch: str) -> bool:
    if not _BRANCH_NAME.fullmatch(branch) or ".." in branch:
        return False
    return not branch.endswith(("/", ".", ".lock"))


def check_items(values: Sequence[str], label: str) -> tuple[str, ...]:
    """Return the entries without empty ones. Raises InvalidInputError."""
    if len(values) > MAX_ITEMS:
        raise InvalidInputError(f"{label} may hold at most {MAX_ITEMS} entries.")
    return tuple(check_text(value, f"Each entry of {label}") for value in values if value.strip())


def check_text(value: str, label: str, *, required: bool = False) -> str:
    """Return the text without spaces around it. Raises InvalidInputError."""
    cleaned = value.strip()
    if required and not cleaned:
        raise InvalidInputError(f"{label} must not be empty.")
    if len(cleaned) > MAX_TEXT_LENGTH:
        raise InvalidInputError(f"{label} must be at most {MAX_TEXT_LENGTH} characters.")
    return cleaned


def validate_report(report: WorkReport) -> WorkReport:
    """Return the report with every field cleaned. Raises InvalidInputError."""
    summary = check_text(report.summary, "Summary", required=True)
    problems = check_text(report.problems, "Problems")
    no_checks_reason = check_text(report.no_checks_reason, "Reason for no checks")
    if not report.checks and not no_checks_reason:
        raise InvalidInputError(
            "report_result requires at least one check, or a no_checks_reason explaining why."
        )
    if len(report.commits) > MAX_COMMITS:
        raise InvalidInputError(f"At most {MAX_COMMITS} commits may be listed in one report.")
    if len(report.checks) > MAX_ITEMS:
        raise InvalidInputError(f"checks may hold at most {MAX_ITEMS} entries.")
    for check in report.checks:
        check_text(check.name, "Check name", required=True)
        check_text(check.note, "Check note")
    return WorkReport(
        summary=summary,
        checks=report.checks,
        no_checks_reason=no_checks_reason,
        commits=check_items(report.commits, "commits"),
        problems=problems,
        not_done=check_items(report.not_done, "not_done"),
        runs=check_items(report.runs, "runs"),
        artifacts=check_items(report.artifacts, "artifacts"),
        pull_requests=check_items(report.pull_requests, "pull_requests"),
    )


def check_names(agent: str, model: str, computer: str) -> None:
    """Raises InvalidInputError if an agent does not say who it is."""
    if not agent or not model:
        raise InvalidInputError("take_task requires both the agent name and its exact model.")
    if max(len(agent), len(model), len(computer)) > MAX_NAME_LENGTH:
        raise InvalidInputError(f"Each name must be at most {MAX_NAME_LENGTH} characters.")
