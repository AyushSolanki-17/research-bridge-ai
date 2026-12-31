"""What can be refused about research questions."""

from research_bridge_server.core.exceptions import NotFound, RefusedByRule


class QuestionNotFound(NotFound):
    """There is no such research question in the person's organization."""


class QuestionChanged(RefusedByRule):
    """The person changed an older version of a research question."""


class QuestionStateInvalid(RefusedByRule):
    """The research question is missing the answer or reason required by its state."""
