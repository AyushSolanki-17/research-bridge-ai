"""Builds the ArtifactService for requests and MCP tools."""

from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Connection

from research_bridge_server.artifacts.service import ArtifactHooks, ArtifactService
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.core.identity import Person
from research_bridge_server.files.service import FileService
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.projects.service import ProjectService


def get_file_service(request: Request) -> FileService:
    """Return the configured FileService, falling back to FILES_DIR."""
    store = getattr(request.app.state, "file_store", None)
    return FileService(store)


def artifact_service(
    request: Request,
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    files: Annotated[FileService, Depends(get_file_service)],
) -> ArtifactService:
    """Give a route the ArtifactService for this request."""
    hooks = ArtifactHooks(
        missing_parts_checker=getattr(request.app.state, "missing_parts_checker", None),
        changed_files_provider=getattr(request.app.state, "guide_changed_files", None),
    )
    return ArtifactService(transaction, person, now, projects, files, hooks)


def build_artifact_service(
    connection: Connection,
    person: Person,
    now: datetime,
    files: FileService | None = None,
) -> ArtifactService:
    """Factory for MCP tools and other non-route callers."""
    projects = ProjectService(connection, person, now)
    return ArtifactService(connection, person, now, projects, files or FileService())


type Artifacts = Annotated[ArtifactService, Depends(artifact_service)]
