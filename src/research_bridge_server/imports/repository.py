"""Reads and writes import previews and source key mappings."""

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, insert, select, update

from research_bridge_server.database.tables.imports import (
    import_previews_table,
    imported_items_table,
)
from research_bridge_server.imports.models import (
    ImportPreview,
    ImportProblem,
    ImportRow,
    MilestoneMode,
)


class ImportRepository:
    """Repository of import previews and source keys for one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def existing_source_hashes(self, project_id: str) -> dict[str, tuple[str, str]]:
        """Return {source_key: (ticket_id, source_hash)} for a project."""
        rows = self._conn.execute(
            select(
                imported_items_table.c.source_key,
                imported_items_table.c.ticket_id,
                imported_items_table.c.source_hash,
            )
            .where(imported_items_table.c.organization_id == self._org)
            .where(imported_items_table.c.project_id == project_id)
        ).all()
        return {row.source_key: (row.ticket_id, row.source_hash) for row in rows}

    def record_source(
        self,
        item_id: str,
        project_id: str,
        source_key: str,
        ticket_id: str,
        source_hash: str,
        now: datetime,
    ) -> None:
        """Save or update a source_key -> ticket_id mapping."""
        existing = self._conn.scalar(
            select(imported_items_table.c.id)
            .where(imported_items_table.c.organization_id == self._org)
            .where(imported_items_table.c.project_id == project_id)
            .where(imported_items_table.c.source_key == source_key)
        )
        if existing is not None:
            self._conn.execute(
                update(imported_items_table)
                .where(imported_items_table.c.id == existing)
                .values(ticket_id=ticket_id, source_hash=source_hash)
            )
            return
        self._conn.execute(
            insert(imported_items_table).values(
                id=item_id,
                organization_id=self._org,
                project_id=project_id,
                source_key=source_key,
                ticket_id=ticket_id,
                source_hash=source_hash,
                created_at=now,
            )
        )

    def save_preview(self, preview: ImportPreview, created_by: str, now: datetime) -> None:
        """Persist a new import preview."""
        payload = {
            "new": [_dump_row(r) for r in preview.new],
            "changed": [_dump_row(r) for r in preview.changed],
            "already_here": [_dump_row(r) for r in preview.already_here],
            "possible_duplicates": [_dump_row(r) for r in preview.possible_duplicates],
            "problems": [{"line": p.line, "message": p.message} for p in preview.problems],
        }
        self._conn.execute(
            insert(import_previews_table).values(
                id=preview.id,
                organization_id=self._org,
                project_id=preview.project_id,
                source=preview.source,
                milestone_mode=preview.milestone_mode.value,
                preview=payload,
                snapshot_ticket_count=preview.snapshot_ticket_count,
                status=preview.status,
                created_by=created_by,
                created_at=now,
            )
        )

    def find_preview(self, import_id: str) -> ImportPreview | None:
        """Return one preview, or None."""
        row = self._conn.execute(
            select(import_previews_table)
            .where(import_previews_table.c.organization_id == self._org)
            .where(import_previews_table.c.id == import_id)
        ).first()
        if row is None:
            return None
        data: dict[str, Any] = row.preview or {}
        return ImportPreview(
            id=row.id,
            project_id=row.project_id,
            source=row.source,
            milestone_mode=MilestoneMode(row.milestone_mode),
            new=tuple(_load_row(r) for r in data.get("new", [])),
            changed=tuple(_load_row(r) for r in data.get("changed", [])),
            already_here=tuple(_load_row(r) for r in data.get("already_here", [])),
            possible_duplicates=tuple(_load_row(r) for r in data.get("possible_duplicates", [])),
            problems=tuple(
                ImportProblem(line=int(p["line"]), message=str(p["message"]))
                for p in data.get("problems", [])
            ),
            snapshot_ticket_count=row.snapshot_ticket_count,
            status=row.status,
        )

    def mark_confirmed(self, import_id: str) -> None:
        """Mark a preview confirmed so it cannot be applied twice."""
        self._conn.execute(
            update(import_previews_table)
            .where(import_previews_table.c.organization_id == self._org)
            .where(import_previews_table.c.id == import_id)
            .values(status="confirmed")
        )


def _dump_row(row: ImportRow) -> dict[str, object]:
    return {
        "source_key": row.source_key,
        "title": row.title,
        "description": row.description,
        "side": row.side,
        "checks": list(row.checks),
        "milestone": row.milestone,
        "line": row.line,
    }


def _load_row(data: dict[str, Any]) -> ImportRow:
    return ImportRow(
        source_key=str(data["source_key"]),
        title=str(data["title"]),
        description=str(data.get("description", "")),
        side=str(data.get("side", "engineering")),
        checks=tuple(str(c) for c in data.get("checks", ())),
        milestone=data.get("milestone"),
        line=int(data.get("line", 0)),
    )
