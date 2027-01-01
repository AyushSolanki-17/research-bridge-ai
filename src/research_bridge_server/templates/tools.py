"""MCP tools returning templates and short guidelines (max 300 words)."""

from mcp.server import MCPServer

from research_bridge_server.agent_tasks.exceptions import AgentForbidden
from research_bridge_server.github.dependencies import build_github_service
from research_bridge_server.mcp.tool_calls import OpenCall, ToolCall
from research_bridge_server.templates.dependencies import build_template_service
from research_bridge_server.templates.repository_file import refresh_from_repository


def register_template_tools(mcp: MCPServer, open_call: OpenCall) -> None:
    """Register get_template and get_guidelines MCP tools."""

    @mcp.tool()
    def get_template(project_id: str, kind: str) -> dict[str, object] | None:
        """Return the template for an artifact kind in this project."""
        with open_call() as call:
            _require_project(call, project_id)
            templates = build_template_service(call.connection, call.caller.person, call.now)
            found = templates.template_for(project_id, kind)
            if found is None:
                return None
            github = build_github_service(call.connection, call.caller.person, call.now)
            item = refresh_from_repository(templates, github, found)
            return {
                "id": item.id,
                "name": item.name,
                "kind": item.kind,
                "text": item.text,
                "must_have": list(item.must_have),
                "lives_in": item.lives_in,
            }

    @mcp.tool()
    def get_guidelines(project_id: str, kind: str) -> dict[str, object]:
        """Return guidelines matching this kind of work, capped at 300 words together."""
        with open_call() as call:
            _require_project(call, project_id)
            items, truncated = build_template_service(
                call.connection, call.caller.person, call.now
            ).guidelines_for_work(project_id, kind)
            return {
                "guidelines": [
                    {"id": g.id, "name": g.name, "text": g.text, "given_when": g.given_when}
                    for g in items
                ],
                "truncated": truncated,
            }


def _require_project(call: ToolCall, project_id: str) -> None:
    if not call.caller.can_see_project(project_id):
        raise AgentForbidden("Your agent token does not allow access to this project.")
