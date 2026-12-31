"""Requests and responses of hypotheses."""

from typing import TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT, RequiredText
from research_bridge_server.hypotheses.models import Hypothesis, HypothesisState


@with_config(STRICT)
class CreateHypothesisRequest(TypedDict):
    """A new hypothesis tied to a research question."""

    question_id: RequiredText
    text: RequiredText


@with_config(STRICT)
class UpdateHypothesisRequest(TypedDict, total=False):
    """Only the fields to change on a hypothesis, with its current version."""

    text: RequiredText
    state: HypothesisState
    version: int


class HypothesisResponse(BaseModel):
    """A hypothesis as a caller gets it."""

    id: str
    question_id: str
    text: str
    state: HypothesisState
    version: int

    @classmethod
    def of(cls, hypothesis: Hypothesis) -> "HypothesisResponse":
        """Build the answer for a hypothesis."""
        return cls(
            id=hypothesis.id,
            question_id=hypothesis.question_id,
            text=hypothesis.text,
            state=hypothesis.state,
            version=hypothesis.version,
        )
