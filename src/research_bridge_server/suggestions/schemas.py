"""What a suggestion route receives and answers."""

from pydantic import BaseModel, ConfigDict, Field

from research_bridge_server.suggestions.models import Suggestion, SuggestionKind, SuggestionState


class SuggestionAnswer(BaseModel):
    """Public shape of a suggestion."""

    id: str
    kind: SuggestionKind
    text: str
    reason: str
    sources: list[str]
    agent: str
    model: str
    task_id: str
    state: SuggestionState
    refusal_reason: str | None
    created_record_id: str | None

    @classmethod
    def from_model(cls, item: Suggestion) -> "SuggestionAnswer":
        """Build from a domain model."""
        return cls(
            id=item.id,
            kind=item.kind,
            text=item.text,
            reason=item.reason,
            sources=list(item.sources),
            agent=item.agent,
            model=item.model,
            task_id=item.task_id,
            state=item.state,
            refusal_reason=item.refusal_reason,
            created_record_id=item.created_record_id,
        )


class AcceptSuggestionBody(BaseModel):
    """Input to accept a suggestion, optionally editing its text."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, max_length=10_000)


class RefuseSuggestionBody(BaseModel):
    """Input to refuse a suggestion with a reason."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=10_000)
