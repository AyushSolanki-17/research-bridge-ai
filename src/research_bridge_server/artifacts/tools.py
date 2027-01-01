"""MCP tools for listing, reading and saving artifacts."""

from mcp.server import MCPServer

from research_bridge_server.agent_tasks.access import TaskRecords
from research_bridge_server.artifacts.dependencies import build_artifact_service
from research_bridge_server.artifacts.exceptions import ArtifactAccessDenied
from research_bridge_server.artifacts.models import (
    Artifact,
    ArtifactKind,
    ArtifactLocation,
    ArtifactState,
)
from research_bridge_server.mcp.tool_calls import OpenCall, ToolCall


def register_artifact_tools(mcp: MCPServer, open_call: OpenCall) -> None:
    """Register list_artifacts, read_artifact and save_artifact MCP tools."""
    _register_read_tools(mcp, open_call)
    _register_write_tools(mcp, open_call)


def _register_read_tools(mcp: MCPServer, open_call: OpenCall) -> None:
    @mcp.tool()
    def list_artifacts(task_id: str) -> list[dict[str, object]]:
        """List artifacts linked to this task's ticket."""
        with open_call() as call:
            ticket_id, project_id = _task_scope(call, task_id)
            service = build_artifact_service(call.connection, call.caller.person, call.now)
            return [
                _summary(item)
                for item in service.list_for_project(project_id)
                if ticket_id in item.links.tickets
            ]

    @mcp.tool()
    def read_artifact(task_id: str, artifact_id: str) -> dict[str, object]:
        """Read an artifact only if it is linked to this task's ticket."""
        with open_call() as call:
            ticket_id, _ = _task_scope(call, task_id)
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
        name: str,
        kind: str,
        content: str,
        note: str = "",
        address: str = "",
    ) -> dict[str, object]:
        """Save a new artifact as a proposed suggestion for a person to accept or refuse."""
        with open_call() as call:
            ticket_id, project_id = _task_scope(call, task_id)
            service = build_artifact_service(call.connection, call.caller.person, call.now)
            location = ArtifactLocation.GITHUB if address and not content else ArtifactLocation.HERE
            created = service.create(
                project_id,
                {
                    "name": name,
                    "kind": ArtifactKind(kind),
                    "lives_in": location,
                    "address": address,
                    "content": content,
                    "note": note,
                    "links": {"tickets": [ticket_id]},
                },
                made_by="agent",
                state=ArtifactState.PROPOSED,
            )
            return _summary(created)


def _task_scope(call: ToolCall, task_id: str) -> tuple[str, str]:
    records = TaskRecords.of(call.connection, call.caller.person.organization_id)
    row = records.tasks.find(task_id)
    if row is None or not call.caller.can_see_project(row.project_id):
        raise ArtifactAccessDenied("Task not found or not accessible to this agent.")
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
