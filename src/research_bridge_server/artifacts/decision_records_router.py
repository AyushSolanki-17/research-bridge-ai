"""Web routes for decision records in the repository."""

from typing import Annotated, NotRequired, TypedDict

from fastapi import APIRouter, Depends, Request
from pydantic import with_config

from research_bridge_server.artifacts.decision_records import DecisionRecordService
from research_bridge_server.artifacts.decision_records_sync import sync_project_decision_records
from research_bridge_server.artifacts.dependencies import Artifacts
from research_bridge_server.artifacts.schemas import (
    AcceptDecisionRecordResponse,
    ArtifactResponse,
    ReplaceDecisionRecordResponse,
)
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.core.schemas import STRICT
from research_bridge_server.github.dependencies import GitHub
from research_bridge_server.projects.dependencies import Projects

router = APIRouter(prefix="/api", tags=["artifacts"])


@with_config(STRICT)
class AcceptDecisionRecordRequest(TypedDict, total=False):
    """Optional updated text when accepting a decision record."""

    text: str | None
    can_write: bool


@with_config(STRICT)
class SendBackDecisionRecordRequest(TypedDict):
    """Comment explaining why the proposed decision record is sent back."""

    comment: str


@with_config(STRICT)
class ReplaceDecisionRecordRequest(TypedDict):
    """New decision record that replaces an accepted one."""

    name: str
    content: NotRequired[str]
    address: NotRequired[str]
    decisions: NotRequired[list[str]]


def decision_record_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    artifacts: Artifacts,
) -> DecisionRecordService:
    """Build DecisionRecordService for this request."""
    return DecisionRecordService(transaction, person, now, projects, artifacts)


type DecisionRecords = Annotated[DecisionRecordService, Depends(decision_record_service)]


@router.get("/projects/{project_id}/decision-records")
def list_decision_records(project_id: str, records: DecisionRecords) -> list[ArtifactResponse]:
    """List all decision records in a project."""
    return [ArtifactResponse.of(item) for item in records.list_for_project(project_id)]


@router.post("/projects/{project_id}/decision-records/sync")
def sync_decision_records(
    project_id: str,
    request: Request,
    records: DecisionRecords,
    artifacts: Artifacts,
    github: GitHub,
    repository_id: str | None = None,
) -> dict[str, object]:
    """Read docs/decisions/*.md from GitHub (if given) and report duplicate MADR numbers."""
    import os

    secrets_key: str = getattr(request.app.state, "secrets_key", None) or os.environ.get(
        "SECRETS_KEY", ""
    )
    injected = getattr(request.app.state, "contents_client", None)
    return sync_project_decision_records(
        project_id, repository_id, (records, artifacts, github), (secrets_key, injected)
    )


@router.post("/decision-records/{record_id}/accept")
def accept_decision_record(
    record_id: str, body: AcceptDecisionRecordRequest, records: DecisionRecords
) -> AcceptDecisionRecordResponse:
    """Accept a proposed decision record."""
    result = records.accept(
        record_id, text=body.get("text"), can_write=body.get("can_write", False)
    )
    return AcceptDecisionRecordResponse(
        record=ArtifactResponse.of(result.record),
        needs_manual_copy=result.needs_manual_copy,
        copy_text=result.copy_text,
    )


@router.post("/decision-records/{record_id}/send-back")
def send_back_decision_record(
    record_id: str, body: SendBackDecisionRecordRequest, records: DecisionRecords
) -> ArtifactResponse:
    """Send a proposed decision record back with a comment."""
    return ArtifactResponse.of(records.send_back(record_id, body["comment"]))


@router.post("/decision-records/{record_id}/replace")
def replace_decision_record(
    record_id: str, body: ReplaceDecisionRecordRequest, records: DecisionRecords
) -> ReplaceDecisionRecordResponse:
    """Replace an accepted decision record with a new one."""
    old, new = records.replace_record(
        record_id,
        name=body["name"],
        content=body.get("content", ""),
        address=body.get("address", ""),
        decisions=body.get("decisions"),
    )
    return ReplaceDecisionRecordResponse(
        replaced=ArtifactResponse.of(old),
        replacement=ArtifactResponse.of(new),
    )
