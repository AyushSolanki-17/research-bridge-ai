"""Reads and writes templates and guidelines for one organization."""

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Row, delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as insert_if_new

from research_bridge_server.database.tables.templates import (
    guidelines_table,
    template_seeds_table,
    templates_table,
)
from research_bridge_server.templates.models import Guideline, Template


class TemplateRepository:
    """Repository of templates and guidelines for one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def claim_seeding(self, project_id: str) -> bool:
        """Return True once for each project: when its default templates must be added."""
        claimed = self._conn.execute(
            insert_if_new(template_seeds_table)
            .values(organization_id=self._org, project_id=project_id)
            .on_conflict_do_nothing()
            .returning(template_seeds_table.c.project_id)
        ).first()
        return claimed is not None

    def find_for_kind(self, project_id: str, kind: str) -> Template | None:
        """Return the newest template of a kind, so a person's own comes before a default."""
        query = (
            select(templates_table)
            .where(templates_table.c.organization_id == self._org)
            .where(templates_table.c.project_id == project_id)
            .where(templates_table.c.kind == kind)
            .order_by(templates_table.c.created_at.desc(), templates_table.c.name)
        )
        row = self._conn.execute(query.limit(1)).first()
        return _to_template(row) if row is not None else None

    def list_templates(self, project_id: str, *, kind: str | None = None) -> list[Template]:
        """Return templates of a project, optionally filtered by kind."""
        query = (
            select(templates_table)
            .where(templates_table.c.organization_id == self._org)
            .where(templates_table.c.project_id == project_id)
        )
        if kind is not None:
            query = query.where(templates_table.c.kind == kind)
        rows = self._conn.execute(query.order_by(templates_table.c.name)).all()
        return [_to_template(row) for row in rows]

    def find_template(self, template_id: str) -> Template | None:
        """Return one template, or None."""
        row = self._conn.execute(
            select(templates_table)
            .where(templates_table.c.organization_id == self._org)
            .where(templates_table.c.id == template_id)
        ).first()
        return _to_template(row) if row is not None else None

    def add_template(self, item: Template, created_by: str, now: datetime) -> None:
        """Insert a template."""
        self._conn.execute(
            insert(templates_table).values(
                id=item.id,
                organization_id=self._org,
                project_id=item.project_id,
                name=item.name,
                kind=item.kind,
                text=item.text,
                must_have=list(item.must_have),
                used=item.used,
                lives_in=item.lives_in,
                created_by=created_by,
                created_at=now,
            )
        )

    def save_template(self, item: Template) -> None:
        """Update an existing template."""
        self._conn.execute(
            update(templates_table)
            .where(templates_table.c.organization_id == self._org)
            .where(templates_table.c.id == item.id)
            .values(
                name=item.name,
                kind=item.kind,
                text=item.text,
                must_have=list(item.must_have),
                used=item.used,
                lives_in=item.lives_in,
            )
        )

    def delete_template(self, template_id: str) -> bool:
        """Delete a template."""
        result = self._conn.execute(
            delete(templates_table)
            .where(templates_table.c.organization_id == self._org)
            .where(templates_table.c.id == template_id)
        )
        return result.rowcount > 0

    def list_guidelines(self, project_id: str, *, given_when: str | None = None) -> list[Guideline]:
        """Return guidelines of a project, optionally matching given_when or 'always'."""
        query = (
            select(guidelines_table)
            .where(guidelines_table.c.organization_id == self._org)
            .where(guidelines_table.c.project_id == project_id)
        )
        if given_when is not None:
            query = query.where(guidelines_table.c.given_when.in_([given_when, "always"]))
        rows = self._conn.execute(
            query.order_by(guidelines_table.c.created_at, guidelines_table.c.name)
        ).all()
        return [_to_guideline(row) for row in rows]

    def find_guideline(self, guideline_id: str) -> Guideline | None:
        """Return one guideline, or None."""
        row = self._conn.execute(
            select(guidelines_table)
            .where(guidelines_table.c.organization_id == self._org)
            .where(guidelines_table.c.id == guideline_id)
        ).first()
        return _to_guideline(row) if row is not None else None

    def add_guideline(self, item: Guideline, created_by: str, now: datetime) -> None:
        """Insert a guideline."""
        self._conn.execute(
            insert(guidelines_table).values(
                id=item.id,
                organization_id=self._org,
                project_id=item.project_id,
                name=item.name,
                text=item.text,
                given_when=item.given_when,
                created_by=created_by,
                created_at=now,
            )
        )

    def save_guideline(self, item: Guideline) -> None:
        """Update a guideline."""
        self._conn.execute(
            update(guidelines_table)
            .where(guidelines_table.c.organization_id == self._org)
            .where(guidelines_table.c.id == item.id)
            .values(name=item.name, text=item.text, given_when=item.given_when)
        )

    def delete_guideline(self, guideline_id: str) -> bool:
        """Delete a guideline."""
        result = self._conn.execute(
            delete(guidelines_table)
            .where(guidelines_table.c.organization_id == self._org)
            .where(guidelines_table.c.id == guideline_id)
        )
        return result.rowcount > 0


def _to_template(row: Row[tuple[Any, ...]]) -> Template:
    return Template(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        kind=row.kind,
        text=row.text,
        must_have=tuple(row.must_have or ()),
        used=row.used,
        lives_in=row.lives_in,
    )


def _to_guideline(row: Row[tuple[Any, ...]]) -> Guideline:
    return Guideline(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        text=row.text,
        given_when=row.given_when,
    )
