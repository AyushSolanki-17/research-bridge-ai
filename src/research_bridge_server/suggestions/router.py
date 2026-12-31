"""Web routes for reviewing agent research suggestions."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.paper_search.openalex_client import OpenAlex
from research_bridge_server.suggestions.models import Suggestion, SuggestionKind, SuggestionState
from research_bridge_server.suggestions.service import SuggestionService

router = APIRouter(prefix="/api", tags=["suggestions"])


def _suggestions(
    connection: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
) -> SuggestionService:
    return SuggestionService(connection, person, now)


Suggestions = Annotated[SuggestionService, Depends(_suggestions)]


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


@router.get("/projects/{project_id}/suggestions")
def list_suggestions(
    project_id: str,
    suggestions: Suggestions,
    state: SuggestionState | None = None,
) -> list[SuggestionAnswer]:
    """List agent suggestions for a project."""
    return [
        SuggestionAnswer.from_model(item)
        for item in suggestions.list_for_project(project_id, state=state)
    ]


@router.post("/suggestions/{suggestion_id}/accept")
def accept_suggestion(
    suggestion_id: str,
    body: AcceptSuggestionBody,
    suggestions: Suggestions,
    request: Request,
) -> SuggestionAnswer:
    """Accept a suggestion and create a normal record with the person as author."""
    openalex: OpenAlex | None = getattr(request.app.state, "openalex", None)
    item = suggestions.accept(suggestion_id, text=body.text, openalex=openalex)
    return SuggestionAnswer.from_model(item)


@router.post("/suggestions/{suggestion_id}/refuse")
def refuse_suggestion(
    suggestion_id: str,
    body: RefuseSuggestionBody,
    suggestions: Suggestions,
) -> SuggestionAnswer:
    """Refuse a suggestion with a reason."""
    item = suggestions.refuse(suggestion_id, body.reason)
    return SuggestionAnswer.from_model(item)
