"""What can be refused about research questions, hypotheses and decisions."""

from research_bridge_server.core.exceptions import NotFound, RefusedByRule


class QuestionNotFound(NotFound):
    """There is no such research question in the person's organization."""


class HypothesisNotFound(NotFound):
    """There is no such hypothesis in the person's organization."""


class DecisionNotFound(NotFound):
    """There is no such decision in the person's organization."""


class ResearchRecordChanged(RefusedByRule):
    """The person changed an older version of a research question or hypothesis."""


class QuestionStateInvalid(RefusedByRule):
    """The research question is missing the answer or reason required by its state."""


class DecisionAlreadyReplaced(RefusedByRule):
    """This decision has already been replaced by a newer decision."""
