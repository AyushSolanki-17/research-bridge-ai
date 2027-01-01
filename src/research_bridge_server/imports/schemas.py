"""Requests and responses for backlog and GitHub issue imports."""

from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT
from research_bridge_server.imports.models import ImportPreview, ImportRow, MilestoneMode


@with_config(STRICT)
class PreviewImportRequest(TypedDict, total=False):
    """Source for an import preview: markdown/csv text or a connected repository ID."""

    format: str
    content: str
    repository_id: str
    milestone_mode: MilestoneMode


@with_config(STRICT)
class ConfirmImportRequest(TypedDict, total=False):
    """Confirmation options when applying a saved import preview."""

    overwrite_changed: NotRequired[bool]


class ImportRowResponse(BaseModel):
    """One parsed row inside a preview."""

    source_key: str
    title: str
    description: str
    side: str
    checks: list[str]
    milestone: str | None
    line: int

    @classmethod
    def of(cls, row: ImportRow) -> "ImportRowResponse":
        """Build from domain model."""
        return cls(
            source_key=row.source_key,
            title=row.title,
            description=row.description,
            side=row.side,
            checks=list(row.checks),
            milestone=row.milestone,
            line=row.line,
        )


class ImportProblemResponse(BaseModel):
    """A parse problem with its line number."""

    line: int
    message: str


class ImportPreviewResponse(BaseModel):
    """Classified preview returned before confirmation."""

    id: str
    project_id: str
    source: str
    milestone_mode: MilestoneMode
    new: list[ImportRowResponse]
    changed: list[ImportRowResponse]
    already_here: list[ImportRowResponse]
    possible_duplicates: list[ImportRowResponse]
    problems: list[ImportProblemResponse]
    status: str

    @classmethod
    def of(cls, preview: ImportPreview) -> "ImportPreviewResponse":
        """Build from domain model."""
        return cls(
            id=preview.id,
            project_id=preview.project_id,
            source=preview.source,
            milestone_mode=preview.milestone_mode,
            new=[ImportRowResponse.of(r) for r in preview.new],
            changed=[ImportRowResponse.of(r) for r in preview.changed],
            already_here=[ImportRowResponse.of(r) for r in preview.already_here],
            possible_duplicates=[ImportRowResponse.of(r) for r in preview.possible_duplicates],
            problems=[
                ImportProblemResponse(line=p.line, message=p.message) for p in preview.problems
            ],
            status=preview.status,
        )


class ConfirmImportResponse(BaseModel):
    """Summary of what confirming an import created or updated."""

    import_id: str
    created: int
    updated: int
    skipped: int
