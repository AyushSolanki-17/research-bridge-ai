"""What can be refused about repositories and pull requests."""

from research_bridge_server.core.exceptions import (
    ConflictError,
    ExternalServiceError,
    InvalidInputError,
    NotFoundError,
)


class RepositoryNotFound(NotFoundError):
    """There is no such repository in the person's organization."""


class PullRequestNotFound(NotFoundError):
    """There is no such pull request in the person's organization."""


class RepositoryAlreadyAdded(ConflictError):
    """This repository is already connected to the project."""


class PullRequestAlreadyLinked(ConflictError):
    """This sprint part and repository already have a pull request."""


class InvalidRepositoryAddress(InvalidInputError):
    """The repository address or pull request URL could not be understood."""


class GitHubError(ExternalServiceError):
    """GitHub could not answer cleanly."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
