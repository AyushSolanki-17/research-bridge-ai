"""Web routes for previewing and confirming backlog imports."""

from fastapi import APIRouter

from research_bridge_server.imports.dependencies import Imports
from research_bridge_server.imports.schemas import (
    ConfirmImportRequest,
    ConfirmImportResponse,
    ImportPreviewResponse,
    PreviewImportRequest,
)

router = APIRouter(prefix="/api", tags=["imports"])


@router.post("/projects/{project_id}/imports/preview")
def preview_import(
    project_id: str, body: PreviewImportRequest, imports: Imports
) -> ImportPreviewResponse:
    """Parse and classify rows before saving anything."""
    return ImportPreviewResponse.of(imports.preview(project_id, body))


@router.post("/imports/{import_id}/confirm")
def confirm_import(
    import_id: str, body: ConfirmImportRequest, imports: Imports
) -> ConfirmImportResponse:
    """Apply a pending preview atomically."""
    created, updated, skipped = imports.confirm(import_id, body)
    return ConfirmImportResponse(
        import_id=import_id,
        created=created,
        updated=updated,
        skipped=skipped,
    )
