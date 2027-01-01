"""Preview and confirm backlog imports all-or-nothing."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.exceptions import ConflictError, InvalidInputError, NotFoundError
from research_bridge_server.core.identity import Person
from research_bridge_server.imports.models import (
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
from research_bridge_server.tickets.models import Side
from research_bridge_server.tickets.service import TicketFilter, TicketService


class ImportNotFound(NotFoundError):
    """There is no such import preview in the person's organization."""


class ImportConflict(ConflictError):
    """The project changed after the preview or the preview was already confirmed."""


class ImportService:
    """Handles import previews and atomic confirmation for one organization."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        tickets: TicketService,
        sprints: SprintService,
    ) -> None:
        self._person = person
        self._now = now
        self._projects = projects
        self._tickets = tickets
        self._sprints = sprints
        self._repo = ImportRepository(connection, person.organization_id)

    def preview(self, project_id: str, request: PreviewImportRequest) -> ImportPreview:
        """Parse and classify rows against the current project without saving tickets."""
        self._projects.find(project_id)
        rows, problems, source = _parse_source(request)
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
            snapshot_ticket_count=len(current_tickets),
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
        current_count = len(list(self._tickets.find_all(preview.project_id, TicketFilter())))
        if current_count != preview.snapshot_ticket_count:
            raise ImportConflict(
                "The project changed after this preview was created. Run a new preview first."
            )
        sprint_ids = self._ensure_sprints(preview)
        created = self._create_new(preview, sprint_ids)
        updated = 0
        if request.get("overwrite_changed", False):
            updated = self._update_changed(preview)
        self._repo.mark_confirmed(preview.id)
        skipped = len(preview.already_here) + (len(preview.changed) - updated)
        return created, updated, skipped

    def _ensure_sprints(self, preview: ImportPreview) -> dict[str, str]:
        if preview.milestone_mode is not MilestoneMode.SPRINT:
            return {}
        existing = {s.sprint.title: s.sprint.id for s in self._sprints.find_all(preview.project_id)}
        for row in (*preview.new, *preview.changed):
            if row.milestone and row.milestone not in existing:
                created = self._sprints.create(preview.project_id, {"title": row.milestone})
                existing[created.sprint.title] = created.sprint.id
        return existing

    def _create_new(self, preview: ImportPreview, sprint_ids: dict[str, str]) -> int:
        for row in preview.new:
            ticket = self._tickets.create(
                preview.project_id,
                {
                    "title": row.title,
                    "description": row.description,
                    "side": Side(row.side),
                    "checks": list(row.checks),
                    "sprint_id": sprint_ids.get(row.milestone or "") if row.milestone else None,
                },
            ).ticket
            self._repo.record_source(
                str(uuid4()),
                preview.project_id,
                row.source_key,
                ticket.id,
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
            self._tickets.change(
                ticket_id,
                {
                    "version": current.version,
                    "title": row.title,
                    "description": row.description,
                    "checks": list(row.checks),
                },
            )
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
