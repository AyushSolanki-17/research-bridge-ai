"""The web addresses of suggestions."""

from fastapi import APIRouter, Request

from research_bridge_server.paper_search.openalex_client import OpenAlex
from research_bridge_server.suggestions.dependencies import Suggestions
from research_bridge_server.suggestions.models import SuggestionState
from research_bridge_server.suggestions.schemas import (
    AcceptSuggestionBody,
    RefuseSuggestionBody,
    SuggestionAnswer,
)

router = APIRouter(prefix="/api", tags=["suggestions"])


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
