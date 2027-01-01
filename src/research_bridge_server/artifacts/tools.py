"""MCP tools for listing, reading and saving artifacts."""

from mcp.server import MCPServer

from research_bridge_server.agent_tasks.access import TaskRecords
from research_bridge_server.agent_tasks.models import AttemptStatus
from research_bridge_server.artifacts.dependencies import build_artifact_service
from research_bridge_server.artifacts.exceptions import ArtifactAccessDenied
from research_bridge_server.artifacts.models import (
    Artifact,
    ArtifactKind,
    ArtifactLocation,
    ArtifactState,
)
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.mcp.tool_calls import OpenCall, ToolCall


def register_artifact_tools(mcp: MCPServer, open_call: OpenCall) -> None:
    """Register list_artifacts, read_artifact and save_artifact MCP tools."""
    _register_read_tools(mcp, open_call)
    _register_write_tools(mcp, open_call)


def _register_read_tools(mcp: MCPServer, open_call: OpenCall) -> None:
    @mcp.tool()
    def list_artifacts(task_id: str) -> list[dict[str, object]]:
        """List artifacts linked to this task's ticket (must be held by this caller)."""
        with open_call() as call:
            ticket_id, project_id = _held_task_scope(call, task_id, attempt_id=None)
            service = build_artifact_service(call.connection, call.caller.person, call.now)
            return [
                _summary(item)
                for item in service.list_for_project(project_id)
                if ticket_id in item.links.tickets
            ]

    @mcp.tool()
    def read_artifact(task_id: str, artifact_id: str) -> dict[str, object]:
        """Read an artifact only if it is linked to this caller's held task ticket."""
        with open_call() as call:
            ticket_id, _ = _held_task_scope(call, task_id, attempt_id=None)
            service = build_artifact_service(call.connection, call.caller.person, call.now)
            item = service.get(artifact_id)
            if ticket_id not in item.links.tickets:
                raise ArtifactAccessDenied(
                    "Agents may read only artifacts linked to their task's ticket."
                )
            _, data = service.get_content(artifact_id, item.version)
            return {**_summary(item), "content": data.decode("utf-8", errors="replace")}


def _register_write_tools(mcp: MCPServer, open_call: OpenCall) -> None:
    @mcp.tool()
    def save_artifact(
        task_id: str,
        attempt_id: str,
        name: str,
        kind: str,
        content: str,
        content_type: str = "text/markdown",
    ) -> dict[str, object]:
        """Save a new artifact as a proposed suggestion for a person to accept or refuse."""
        with open_call() as call:
            ticket_id, project_id = _held_task_scope(call, task_id, attempt_id=attempt_id)
            try:
                parsed_kind = ArtifactKind(kind)
            except ValueError as error:
                allowed = ", ".join(k.value for k in ArtifactKind)
                raise InvalidInputError(
                    f"Unknown artifact kind '{kind}'. Use one of: {allowed}."
                ) from error
            service = build_artifact_service(call.connection, call.caller.person, call.now)
            created = service.create(
                project_id,
                {
                    "name": name,
                    "kind": parsed_kind,
                    "lives_in": ArtifactLocation.HERE,
                    "content": content,
                    "content_type": content_type,
                    "links": {"tickets": [ticket_id]},
                },
                made_by="agent",
                state=ArtifactState.PROPOSED,
            )
            return _summary(created)


def _held_task_scope(call: ToolCall, task_id: str, *, attempt_id: str | None) -> tuple[str, str]:
    records = TaskRecords.of(call.connection, call.caller.person.organization_id)
    row = records.tasks.find(task_id)
    if row is None or not call.caller.can_see_project(row.project_id):
        raise ArtifactAccessDenied("Task not found or not accessible to this agent.")
    if call.caller.connection_id is not None and row.connection_id != call.caller.connection_id:
        raise ArtifactAccessDenied("This agent does not hold that task.")
    if attempt_id is not None:
        attempts = records.attempts.list_for_tasks([row.id])
        attempt = next((a for a in attempts if a.id == attempt_id), None)
        if attempt is None or attempt.status is not AttemptStatus.ACTIVE:
            raise ArtifactAccessDenied("Pass the active attempt_id for this held task.")
    return row.ticket_id, row.project_id


def _summary(item: Artifact) -> dict[str, object]:
    return {
        "id": item.id,
        "name": item.name,
        "kind": item.kind.value,
        "lives_in": item.lives_in.value,
        "address": item.address,
        "state": item.state.value,
        "version": item.version,
        "may_be_outdated": item.may_be_outdated,
    }
