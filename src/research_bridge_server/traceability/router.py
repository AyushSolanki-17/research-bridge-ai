"""The web addresses of links and traces."""

from fastapi import APIRouter, Response

from research_bridge_server.traceability.dependencies import Links
from research_bridge_server.traceability.models import (
    RecordKind,
)
from research_bridge_server.traceability.schemas import (
    CreateLinkRequest,
    LinkGroupResponse,
    LinkResponse,
    LinksResponse,
    TraceResponse,
    TraceStepResponse,
)

router = APIRouter(prefix="/api", tags=["links"])


@router.get("/{kind}/{record_id}/links")
def list_links(kind: RecordKind, record_id: str, links: Links) -> LinksResponse:
    """Every record linked to this one, grouped by kind."""
    return LinksResponse(
        groups=[LinkGroupResponse.of(group) for group in links.groups_for(kind, record_id)]
    )


@router.post("/projects/{project_id}/links", status_code=201)
def create_link(project_id: str, new: CreateLinkRequest, links: Links) -> LinkResponse:
    """Link two records in the same project."""
    return LinkResponse.of(links.create(project_id, new))


@router.delete("/links/{link_id}", status_code=204)
def delete_link(link_id: str, links: Links) -> Response:
    """Remove a link."""
    links.delete(link_id)
    return Response(status_code=204)


@router.get("/projects/{project_id}/tickets-without-reason")
def tickets_without_reason(project_id: str, links: Links) -> list[dict[str, str]]:
    """List tickets without a reason text or a link to a research reason."""
    return links.tickets_without_reason(project_id)


@router.get("/{kind}/{record_id}/trace")
def trace_record(kind: RecordKind, record_id: str, links: Links) -> TraceResponse:
    """Follow links through question, paper, decision, experiment, ticket, run, claim, section."""
    return TraceResponse(
        steps=[TraceStepResponse.of(step) for step in links.trace(kind, record_id)]
    )
