"""What a person or program sends to add or change hypotheses."""

from typing import TypedDict

from pydantic import with_config

from research_bridge_server.core.schemas import STRICT, RequiredText
from research_bridge_server.hypotheses.models import HypothesisState


@with_config(STRICT)
class NewHypothesis(TypedDict):
    """A new hypothesis tied to a research question."""

    question_id: RequiredText
    text: RequiredText


@with_config(STRICT)
class HypothesisChanges(TypedDict, total=False):
    """Only the fields to change on a hypothesis, with its current version."""

    text: RequiredText
    state: HypothesisState
    version: int
