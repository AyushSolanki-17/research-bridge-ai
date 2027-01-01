"""What can be refused about artifacts."""

from research_bridge_server.core.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)


class ArtifactNotFound(NotFoundError):
    """There is no such artifact or version in the person's organization."""


class ArtifactAccessDenied(PermissionDeniedError):
    """An agent tried to read an artifact not linked to its ticket."""


class ArtifactStateRefused(ConflictError):
    """The artifact cannot be changed or reviewed in its current state."""
