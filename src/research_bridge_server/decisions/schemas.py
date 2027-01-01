"""Requests and responses of decisions."""

from datetime import datetime
from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT, RequiredText
from research_bridge_server.decisions.models import Decision, RefusedOption


@with_config(STRICT)
class RefusedOptionRequest(TypedDict):
    """One refused option and why it was refused."""

    option: RequiredText
    why: RequiredText


@with_config(STRICT)
class CreateDecisionRequest(TypedDict):
    """A new decision or a replacement for an earlier decision."""

    question_id: NotRequired[RequiredText | None]
    text: RequiredText
    reason: RequiredText
    refused: NotRequired[list[RefusedOptionRequest]]


class RefusedOptionResponse(BaseModel):
    """An option that was refused and why."""

    option: str
    why: str

    @classmethod
    def of(cls, refused: RefusedOption) -> "RefusedOptionResponse":
        """Build the answer for a refused option."""
        return cls(option=refused.option, why=refused.why)


class LinkedDecisionRecordResponse(BaseModel):
    """An engineering decision record linked to this research decision."""

    id: str
    name: str
    address: str
    state: str


class DecisionResponse(BaseModel):
    """A decision as a caller gets it."""

    id: str
    question_id: str | None
    text: str
    reason: str
    refused: list[RefusedOptionResponse]
    decided_by: str
    decided_on: datetime
    replaced_by: str | None
    replaces: str | None
    decision_records: list[LinkedDecisionRecordResponse] = []

    @classmethod
    def of(
        cls,
        decision: Decision,
        decision_records: list[LinkedDecisionRecordResponse] | None = None,
    ) -> "DecisionResponse":
        """Build the answer for a decision."""
        return cls(
            id=decision.id,
            question_id=decision.question_id,
            text=decision.text,
            reason=decision.reason,
            refused=[RefusedOptionResponse.of(item) for item in decision.refused],
            decided_by=decision.decided_by,
            decided_on=decision.decided_on,
            replaced_by=decision.replaced_by,
            replaces=decision.replaces,
            decision_records=decision_records or [],
        )
