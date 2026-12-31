"""The MCP tools that read research and suggest records. The docstrings are what agents read."""

from mcp.server import MCPServer

from research_bridge_server.mcp.tool_calls import OpenCall, ToolCall
from research_bridge_server.suggestions.dependencies import build_context, build_suggestions
from research_bridge_server.suggestions.models import Suggestion, SuggestionKind
from research_bridge_server.suggestions.service import SuggestionService


def register_research_tools(mcp: MCPServer, open_call: OpenCall) -> None:
    """Add every research tool to the server."""
    _register_reading(mcp, open_call)
    _register_records(mcp, open_call)
    _register_sources(mcp, open_call)


def _suggestions(call: ToolCall) -> SuggestionService:
    return build_suggestions(call.connection, call.caller, call.now)


def _register_reading(mcp: MCPServer, open_call: OpenCall) -> None:
    @mcp.tool()
    def get_research_context(task_id: str) -> dict[str, object]:
        """Read research questions, decisions, papers, and claims linked to this task's ticket."""
        with open_call() as call:
            return build_context(call.connection, call.caller, call.now).read(task_id)

    @mcp.tool()
    def get_paper(task_id: str, paper_id: str) -> dict[str, object]:
        """Read public metadata for a paper linked to this task's ticket. Never returns PDFs."""
        with open_call() as call:
            context = build_context(call.connection, call.caller, call.now)
            return context.read_paper(task_id, paper_id)


def _register_records(mcp: MCPServer, open_call: OpenCall) -> None:
    @mcp.tool()
    def suggest_question(
        task_id: str,
        attempt_id: str,
        text: str,
        reason: str = "",
        sources: list[str] | None = None,
    ) -> dict[str, object]:
        """Suggest a new research question for a person to accept or refuse."""
        with open_call() as call:
            item = _suggestions(call).suggest(
                task_id,
                attempt_id,
                SuggestionKind.QUESTION,
                text,
                reason=reason,
                sources=sources or (),
            )
            return _suggestion_entry(item)

    @mcp.tool()
    def suggest_decision(
        task_id: str,
        attempt_id: str,
        text: str,
        reason: str = "",
        sources: list[str] | None = None,
    ) -> dict[str, object]:
        """Suggest a new decision for a person to accept or refuse."""
        with open_call() as call:
            item = _suggestions(call).suggest(
                task_id,
                attempt_id,
                SuggestionKind.DECISION,
                text,
                reason=reason,
                sources=sources or (),
            )
            return _suggestion_entry(item)


def _register_sources(mcp: MCPServer, open_call: OpenCall) -> None:
    @mcp.tool()
    def suggest_paper(
        task_id: str,
        attempt_id: str,
        doi: str,
        reason: str = "",
        sources: list[str] | None = None,
    ) -> dict[str, object]:
        """Suggest a paper by DOI. Looked up only when a person accepts it."""
        with open_call() as call:
            item = _suggestions(call).suggest(
                task_id,
                attempt_id,
                SuggestionKind.PAPER,
                doi,
                reason=reason,
                sources=sources or (),
            )
            return _suggestion_entry(item)

    @mcp.tool()
    def suggest_claim(
        task_id: str,
        attempt_id: str,
        text: str,
        reason: str = "",
        sources: list[str] | None = None,
    ) -> dict[str, object]:
        """Suggest a claim for a person to accept or refuse."""
        with open_call() as call:
            item = _suggestions(call).suggest(
                task_id,
                attempt_id,
                SuggestionKind.CLAIM,
                text,
                reason=reason,
                sources=sources or (),
            )
            return _suggestion_entry(item)


def _suggestion_entry(item: Suggestion) -> dict[str, object]:
    return {
        "id": item.id,
        "kind": item.kind.value,
        "text": item.text,
        "reason": item.reason,
        "sources": list(item.sources),
        "agent": item.agent,
        "model": item.model,
        "task_id": item.task_id,
        "state": item.state.value,
    }
