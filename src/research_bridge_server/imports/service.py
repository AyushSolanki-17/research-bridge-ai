"""Preview and confirm backlog imports all-or-nothing."""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.exceptions import ConflictError, InvalidInputError, NotFoundError
from research_bridge_server.core.identity import Person
from research_bridge_server.epics.service import EpicService
from research_bridge_server.github.service import GitHubService
from research_bridge_server.imports.models import (
    NO_CHECKS_FROM_GITHUB,
    PLACEHOLDER_CHECKS,
    ImportPreview,
    ImportProblem,
    ImportRow,
    MilestoneMode,
)
from research_bridge_server.imports.parsers import parse_csv_tickets, parse_markdown_tickets
from research_bridge_server.imports.repository import ImportRepository
from research_bridge_server.imports.schemas import ConfirmImportRequest, PreviewImportRequest
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.sprints.service import SprintService
from research_bridge_server.tickets.editor import TicketInProject
from research_bridge_server.tickets.models import Side
from research_bridge_server.tickets.schemas import UpdateTicketRequest
from research_bridge_server.tickets.service import TicketFilter, TicketService

_MAX_TITLE_LENGTH = 200


class ImportNotFound(NotFoundError):
    """There is no such import preview in the person's organization."""


class ImportConflict(ConflictError):
    """The project changed after the preview or the preview was already confirmed."""


@dataclass(frozen=True, slots=True)
class ImportHooks:
    """Optional integrations for sprints, epics and GitHub issues."""

    sprints: SprintService | None = None
    epics: EpicService | None = None
    github: GitHubService | None = None


class ImportService:
    """Handles import previews and atomic confirmation for one organization."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        tickets: TicketService,
        hooks: ImportHooks = ImportHooks(),
    ) -> None:
        self._person = person
        self._now = now
        self._projects = projects
        self._tickets = tickets
        self._sprints = hooks.sprints
        self._epics = hooks.epics
        self._github = hooks.github
        self._repo = ImportRepository(connection, person.organization_id)

    def preview(self, project_id: str, request: PreviewImportRequest) -> ImportPreview:
        """Parse and classify rows against the current project without saving tickets."""
        self._projects.find(project_id)
        rows, problems, source = self._load_rows(project_id, request)
        current_tickets = list(self._tickets.find_all(project_id, TicketFilter()))
        existing_titles = {entry.ticket.title.strip().lower() for entry in current_tickets}
        known = self._repo.existing_source_hashes(project_id)
        new, changed, already_here, duplicates = _classify_rows(rows, known, existing_titles)
        preview = ImportPreview(
            id=str(uuid4()),
            project_id=project_id,
            source=source,
            milestone_mode=request.get("milestone_mode", MilestoneMode.NONE),
            new=tuple(new),
            changed=tuple(changed),
            already_here=tuple(already_here),
            possible_duplicates=tuple(duplicates),
            problems=tuple(problems),
            snapshot_ticket_count=_ticket_snapshot(current_tickets),
            status="pending",
        )
        self._repo.save_preview(preview, created_by=self._person.id, now=self._now)
        return preview

    def confirm(self, import_id: str, request: ConfirmImportRequest) -> tuple[int, int, int]:
        """Apply a pending preview atomically. Refuses if the project changed meanwhile."""
        preview = self._repo.find_preview(import_id)
        if preview is None:
            raise ImportNotFound("There is no such import preview.")
        if preview.status != "pending":
            raise ImportConflict("This import preview was already confirmed.")
        self._projects.lock(preview.project_id)
        current_tickets = list(self._tickets.find_all(preview.project_id, TicketFilter()))
        if _ticket_snapshot(current_tickets) != preview.snapshot_ticket_count:
            raise ImportConflict(
                "The project changed after this preview was created. Run a new preview first."
            )
        sprint_ids = self._ensure_sprints(preview)
        epic_ids = self._ensure_epics(preview)
        created = self._create_new(preview, sprint_ids, epic_ids)
        updated = 0
        if request.get("overwrite_changed", False):
            updated = self._update_changed(preview)
        self._repo.mark_confirmed(preview.id)
        skipped = len(preview.already_here) + (len(preview.changed) - updated)
        return created, updated, skipped

    def _load_rows(
        self, project_id: str, request: PreviewImportRequest
    ) -> tuple[list[ImportRow], list[ImportProblem], str]:
        repo_id = (request.get("repository_id") or "").strip()
        if repo_id:
            if self._github is None:
                raise InvalidInputError("GitHub integration is not configured.")
            return self._load_github_issues(project_id, repo_id, self._github)
        return _parse_source(request)

    def _load_github_issues(
        self, project_id: str, repository_id: str, github: GitHubService
    ) -> tuple[list[ImportRow], list[ImportProblem], str]:
        repo = github.get_repository(project_id, repository_id)
        issues = github.list_open_issues(repo)
        rows: list[ImportRow] = []
        problems: list[ImportProblem] = []
        for idx, issue in enumerate(issues, start=1):
            if len(issue.title) > _MAX_TITLE_LENGTH:
                problems.append(
                    ImportProblem(
                        line=idx,
                        message=(
                            f"Issue #{issue.number} title is over {_MAX_TITLE_LENGTH} characters."
                        ),
                    )
                )
                continue
            rows.append(
                ImportRow(
                    source_key=f"github:{repo.owner}/{repo.name}#{issue.number}",
                    title=issue.title,
                    description=issue.body,
                    side="engineering",
                    checks=(NO_CHECKS_FROM_GITHUB,),
                    milestone=issue.milestone,
                    line=idx,
                )
            )
        return rows, problems, f"github:{repo.owner}/{repo.name}"

    def _ensure_sprints(self, preview: ImportPreview) -> dict[str, str]:
        if preview.milestone_mode is not MilestoneMode.SPRINT or self._sprints is None:
            return {}
        existing = {s.sprint.title: s.sprint.id for s in self._sprints.find_all(preview.project_id)}
        for row in (*preview.new, *preview.changed):
            if row.milestone and row.milestone not in existing:
                created = self._sprints.create(preview.project_id, {"title": row.milestone})
                existing[created.sprint.title] = created.sprint.id
        return existing

    def _ensure_epics(self, preview: ImportPreview) -> dict[str, str]:
        if preview.milestone_mode is not MilestoneMode.EPIC or self._epics is None:
            return {}
        existing = {e.title: e.id for e in self._epics.list_all(preview.project_id)}
        for row in (*preview.new, *preview.changed):
            if row.milestone and row.milestone not in existing:
                created = self._epics.create(preview.project_id, {"title": row.milestone})
                existing[created.title] = created.id
        return existing

    def _create_new(
        self, preview: ImportPreview, sprint_ids: dict[str, str], epic_ids: dict[str, str]
    ) -> int:
        for row in preview.new:
            created = self._tickets.create(
                preview.project_id,
                {
                    "title": row.title,
                    "description": row.description,
                    "side": Side(row.side),
                    "checks": list(row.checks),
                    "sprint_id": sprint_ids.get(row.milestone or "") if row.milestone else None,
                },
            ).ticket
            if row.milestone and row.milestone in epic_ids:
                self._tickets.change(
                    created.id,
                    {"version": created.version, "epic_id": epic_ids[row.milestone]},
                )
            self._repo.record_source(
                str(uuid4()),
                preview.project_id,
                row.source_key,
                created.id,
                row.content_hash(),
                self._now,
            )
        return len(preview.new)

    def _update_changed(self, preview: ImportPreview) -> int:
        known = self._repo.existing_source_hashes(preview.project_id)
        count = 0
        for row in preview.changed:
            if row.source_key not in known:
                continue
            ticket_id, _ = known[row.source_key]
            current = self._tickets.find(ticket_id).ticket
            changes: UpdateTicketRequest = {
                "version": current.version,
                "title": row.title,
                "description": row.description,
            }
            if row.checks not in PLACEHOLDER_CHECKS:
                changes["checks"] = list(row.checks)
            self._tickets.change(ticket_id, changes)
            self._repo.record_source(
                str(uuid4()),
                preview.project_id,
                row.source_key,
                ticket_id,
                row.content_hash(),
                self._now,
            )
            count += 1
        return count


def _ticket_snapshot(tickets: Sequence[TicketInProject]) -> int:
    """Stable integer fingerprint over all (ticket_id, version) pairs in the project."""
    pairs = sorted(f"{entry.ticket.id}:{entry.ticket.version}" for entry in tickets)
    digest = hashlib.sha256("|".join(pairs).encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") & 0x7FFFFFFF


def _parse_source(
    request: PreviewImportRequest,
) -> tuple[list[ImportRow], list[ImportProblem], str]:
    fmt = request.get("format", "").strip().lower()
    content = request.get("content", "")
    if fmt == "markdown":
        rows, problems = parse_markdown_tickets(content)
        return rows, problems, "markdown"
    if fmt == "csv":
        rows, problems = parse_csv_tickets(content)
        return rows, problems, "csv"
    raise InvalidInputError("Specify format 'markdown' or 'csv' with content to preview.")


def _classify_rows(
    rows: list[ImportRow],
    known: dict[str, tuple[str, str]],
    existing_titles: set[str],
) -> tuple[list[ImportRow], list[ImportRow], list[ImportRow], list[ImportRow]]:
    new: list[ImportRow] = []
    changed: list[ImportRow] = []
    already_here: list[ImportRow] = []
    duplicates: list[ImportRow] = []
    seen_keys: set[str] = set()
    for row in rows:
        if row.source_key in seen_keys:
            duplicates.append(row)
            continue
        seen_keys.add(row.source_key)
        if row.source_key in known:
            _, old_hash = known[row.source_key]
            if row.content_hash() == old_hash:
                already_here.append(row)
            else:
                changed.append(row)
            continue
        if row.title.strip().lower() in existing_titles:
            duplicates.append(row)
            continue
        new.append(row)
    return new, changed, already_here, duplicates
