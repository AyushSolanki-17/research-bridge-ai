"""What can be refused about research questions."""

from research_bridge_server.core.exceptions import ConflictError, NotFoundError


class QuestionNotFound(NotFoundError):
    """There is no such research question in the person's organization."""


class QuestionChanged(ConflictError):
    """The person changed an older version of a research question."""


class QuestionStateInvalid(ConflictError):
    """The research question is missing the answer or reason required by its state."""
