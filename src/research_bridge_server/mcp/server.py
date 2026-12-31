"""MCP server over Streamable HTTP at /mcp.

Calls AgentService directly inside one database transaction per tool call, so MCP tools and web
routes share every rule.
"""

from collections.abc import Callable
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import TypeVar

import anyio.to_thread
from fastapi import FastAPI
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import Engine
from sqlalchemy.exc import DataError
from starlette.datastructures import Headers
from starlette.types import Receive, Scope, Send

from research_bridge_server.agents.exceptions import AgentUnauthorized
from research_bridge_server.agents.models import (
    AgentCaller,
    CheckResult,
    ReportedCheck,
    TaskState,
    WorkReport,
)
from research_bridge_server.agents.service import AgentService, authenticate_agent_token
from research_bridge_server.core.config import AppMode
from research_bridge_server.core.dependencies import current_time
from research_bridge_server.core.exceptions import ProductError
from research_bridge_server.core.http.exception_handlers import error_answer
from research_bridge_server.core.identity import LOCAL_PERSON, Person, current_person
from research_bridge_server.database.engine import transaction
from research_bridge_server.suggestions.models import Suggestion, SuggestionKind
from research_bridge_server.suggestions.service import SuggestionService

_UNSAVABLE = "The request has a character or number that cannot be saved."
_current_caller: ContextVar[AgentCaller] = ContextVar("mcp_agent_caller")
_ResultT = TypeVar("_ResultT")
_Runner = Callable[[Callable[[AgentService], _ResultT]], _ResultT]


class AgentMCPServer:
    """Holds the MCPServer instance and its authenticated Streamable HTTP ASGI app."""

    def __init__(self, app: FastAPI, mode: AppMode) -> None:
        self._app = app
        self._mode = mode
        self._mcp = MCPServer(
            name="research-bridge",
            instructions=(
                "Take a queued task with take_task, read it with read_task, report progress or "
                "ask questions, and finish with report_result. Only a person can mark work Done."
            ),
        )
        _register_tools(self._mcp, self._run, self._run_suggestions)
        self._http_app = self._mcp.streamable_http_app(
            streamable_http_path="/",
            stateless_http=True,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )

    @property
    def mcp(self) -> MCPServer:
        """The underlying MCPServer, whose session_manager runs in the app lifespan."""
        return self._mcp

    def _now(self) -> datetime:
        override = self._app.dependency_overrides.get(current_time)
        if override is not None:
            value: datetime = override()
            return value
        return datetime.now(UTC)

    def _engine(self) -> Engine:
        engine: Engine = self._app.state.engine
        return engine

    def _default_person(self) -> Person:
        override = self._app.dependency_overrides.get(current_person)
        if override is not None:
            value: Person = override()
            return value
        return LOCAL_PERSON

    def _run(self, action: Callable[[AgentService], _ResultT]) -> _ResultT:
        caller = _current_caller.get()
        now = self._now()
        try:
            with transaction(self._engine()) as connection:
                service = AgentService(
                    connection,
                    caller.person,
                    now,
                    allowed_project_ids=caller.allowed_project_ids,
                    connection_id=caller.connection_id,
                )
                return action(service)
        except ProductError as error:
            raise ToolError(str(error)) from error
        except DataError as error:
            raise ToolError(_UNSAVABLE) from error

    def _run_suggestions(self, action: Callable[[SuggestionService], _ResultT]) -> _ResultT:
        caller = _current_caller.get()
        now = self._now()
        try:
            with transaction(self._engine()) as connection:
                service = SuggestionService(
                    connection,
                    caller.person,
                    now,
                    allowed_project_ids=caller.allowed_project_ids,
                    connection_id=caller.connection_id,
                )
                return action(service)
        except ProductError as error:
            raise ToolError(str(error)) from error
        except DataError as error:
            raise ToolError(_UNSAVABLE) from error

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Authenticate the caller and dispatch one Streamable HTTP request."""
        if scope["type"] != "http":
            await self._http_app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        auth_header = headers.get("authorization", "")
        token = _extract_bearer(auth_header)

        try:
            # In a thread: a database that waits must not stop every other request.
            caller = await anyio.to_thread.run_sync(self._resolve_caller, token)
        except AgentUnauthorized as error:
            await error_answer(401, str(error))(scope, receive, send)
            return

        reset_token = _current_caller.set(caller)
        sub_scope = dict(scope)
        sub_scope["path"] = "/"
        sub_scope["raw_path"] = b"/"
        try:
            await self._http_app(sub_scope, receive, send)
        finally:
            _current_caller.reset(reset_token)

    def _resolve_caller(self, token: str | None) -> AgentCaller:
        if token is not None:
            with transaction(self._engine()) as connection:
                return authenticate_agent_token(connection, token, self._now())
        if self._mode is AppMode.SERVER:
            raise AgentUnauthorized("An agent token is required to call /mcp in server mode.")
        return AgentCaller(person=self._default_person())


def _extract_bearer(header: str) -> str | None:
    if not header:
        return None
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer":
        return ""
    # "Bearer" with nothing after it is what a settings file sends when the variable is not set.
    return value.strip() or None


def _register_tools(
    mcp: MCPServer,
    run: Callable[[Callable[[AgentService], object]], object],
    run_suggestions: Callable[[Callable[[SuggestionService], object]], object],
) -> None:
    _register_read_tools(mcp, run)
    _register_write_tools(mcp, run)
    _register_research_tools(mcp, run_suggestions)


def _register_read_tools(
    mcp: MCPServer, run: Callable[[Callable[[AgentService], object]], object]
) -> None:
    @mcp.tool()
    def list_tasks(project_id: str | None = None, state: str | None = None) -> dict[str, object]:
        """List tasks visible to this agent, optionally filtered by project or state."""
        parsed_state = _parse_state(state)

        def action(service: AgentService) -> dict[str, object]:
            tasks = service.list_queue(project_id=project_id, state=parsed_state)
            return {
                "tasks": [
                    {
                        "id": task.id,
                        "ticket_key": task.ticket.key,
                        "title": task.ticket.title,
                        "project_id": task.ticket.project_id,
                        "state": task.state.value,
                        "priority": task.ticket.priority,
                        "for_agent": task.for_agent,
                        "agent": task.agent,
                        "model": task.model,
                    }
                    for task in tasks
                ]
            }

        return run(action)  # type: ignore[return-value]

    @mcp.tool()
    def read_task(task_id: str, attempt_id: str | None = None) -> dict[str, object]:
        """Read only what this task needs: goal, checks, reason, repository, and latest comment.

        Send the attempt_id from take_task if you hold the task, so the person sees you are alive.
        """
        return run(lambda service: service.read_task(task_id, attempt_id))  # type: ignore[return-value]


def _register_write_tools(
    mcp: MCPServer, run: Callable[[Callable[[AgentService], object]], object]
) -> None:
    @mcp.tool()
    def take_task(task_id: str, agent: str, model: str, computer: str = "") -> dict[str, object]:
        """Take a queued task with your agent name and exact model.

        Keep the attempt_id in the answer. Every later call about this task needs it.
        """
        return run(  # type: ignore[return-value]
            lambda service: service.take_task(task_id, agent=agent, model=model, computer=computer)
        )

    @mcp.tool()
    def add_progress(
        task_id: str,
        attempt_id: str,
        note: str,
        runs: list[str] | None = None,
        changed_files: list[str] | None = None,
        commits: list[str] | None = None,
    ) -> dict[str, object]:
        """Add a progress note, optional run IDs, commits, and changed files to a task you hold."""
        return run(  # type: ignore[return-value]
            lambda service: service.add_progress(
                task_id,
                attempt_id,
                note,
                runs=runs or (),
                changed_files=changed_files or (),
                commits=commits or (),
            )
        )

    @mcp.tool()
    def ask_question(task_id: str, attempt_id: str, question: str) -> dict[str, object]:
        """Pause your task with a question. Their answer arrives on your next call."""
        return run(lambda service: service.ask_question(task_id, attempt_id, question))  # type: ignore[return-value]

    @mcp.tool()
    def report_result(  # noqa: PLR0913, PLR0917 (MCP tool schema exposes flat fields for agents)
        task_id: str,
        attempt_id: str,
        summary: str,
        checks: list[dict[str, str]] | None = None,
        no_checks_reason: str = "",
        commits: list[str] | None = None,
        problems: str = "",
        not_done: list[str] | None = None,
        runs: list[str] | None = None,
        artifacts: list[str] | None = None,
        pull_requests: list[str] | None = None,
        changed_files: list[str] | None = None,
    ) -> dict[str, object]:
        """Report your work and move the ticket to Review. Only a person can mark it Done."""
        report = WorkReport(
            summary=summary,
            checks=_parse_checks(checks or ()),
            no_checks_reason=no_checks_reason,
            commits=tuple(commits or ()),
            problems=problems,
            not_done=tuple(not_done or ()),
            runs=tuple(runs or ()),
            artifacts=tuple(artifacts or ()),
            pull_requests=tuple(pull_requests or ()),
        )
        return run(  # type: ignore[return-value]
            lambda service: service.report_result(
                task_id, attempt_id, report, changed_files=changed_files or ()
            )
        )

    @mcp.tool()
    def give_back_task(task_id: str, attempt_id: str, reason: str = "") -> dict[str, object]:
        """Return a task you hold back to the queue."""
        return run(lambda service: service.give_back_task(task_id, attempt_id, reason))  # type: ignore[return-value]


def _register_research_tools(
    mcp: MCPServer,
    run: Callable[[Callable[[SuggestionService], object]], object],
) -> None:
    @mcp.tool()
    def get_research_context(task_id: str) -> dict[str, object]:
        """Read research questions, decisions, papers, and claims linked to this task's ticket."""
        return run(lambda svc: svc.get_research_context(task_id))  # type: ignore[return-value]

    @mcp.tool()
    def get_paper(task_id: str, paper_id: str) -> dict[str, object]:
        """Read public metadata for a paper linked to this task's ticket. Never returns PDFs."""
        return run(lambda svc: svc.get_paper(task_id, paper_id))  # type: ignore[return-value]

    @mcp.tool()
    def suggest_question(
        task_id: str,
        attempt_id: str,
        text: str,
        reason: str = "",
        sources: list[str] | None = None,
    ) -> dict[str, object]:
        """Suggest a new research question for a person to accept or refuse."""
        return _format_suggestion(
            run(  # type: ignore[arg-type]
                lambda svc: svc.suggest(
                    task_id,
                    attempt_id,
                    SuggestionKind.QUESTION,
                    text,
                    reason=reason,
                    sources=sources or (),
                )
            )
        )

    @mcp.tool()
    def suggest_decision(
        task_id: str,
        attempt_id: str,
        text: str,
        reason: str = "",
        sources: list[str] | None = None,
    ) -> dict[str, object]:
        """Suggest a new decision for a person to accept or refuse."""
        return _format_suggestion(
            run(  # type: ignore[arg-type]
                lambda svc: svc.suggest(
                    task_id,
                    attempt_id,
                    SuggestionKind.DECISION,
                    text,
                    reason=reason,
                    sources=sources or (),
                )
            )
        )

    @mcp.tool()
    def suggest_paper(
        task_id: str,
        attempt_id: str,
        doi: str,
        reason: str = "",
        sources: list[str] | None = None,
    ) -> dict[str, object]:
        """Suggest a paper by DOI. Looked up only when a person accepts it."""
        return _format_suggestion(
            run(  # type: ignore[arg-type]
                lambda svc: svc.suggest(
                    task_id,
                    attempt_id,
                    SuggestionKind.PAPER,
                    doi,
                    reason=reason,
                    sources=sources or (),
                )
            )
        )

    @mcp.tool()
    def suggest_claim(
        task_id: str,
        attempt_id: str,
        text: str,
        reason: str = "",
        sources: list[str] | None = None,
    ) -> dict[str, object]:
        """Suggest a claim for a person to accept or refuse."""
        return _format_suggestion(
            run(  # type: ignore[arg-type]
                lambda svc: svc.suggest(
                    task_id,
                    attempt_id,
                    SuggestionKind.CLAIM,
                    text,
                    reason=reason,
                    sources=sources or (),
                )
            )
        )


def _format_suggestion(item: Suggestion) -> dict[str, object]:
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


def _parse_checks(raw_checks: object) -> tuple[ReportedCheck, ...]:
    parsed: list[ReportedCheck] = []
    if not isinstance(raw_checks, (list, tuple)):
        raise ToolError("checks must be a list of {name, result, note} objects.")
    for entry in raw_checks:
        if not isinstance(entry, dict) or "name" not in entry or "result" not in entry:
            raise ToolError("Each check needs a name and a result (passed, failed, or not_run).")
        try:
            outcome = CheckResult(str(entry["result"]))
        except ValueError as error:
            raise ToolError(
                f"Unknown check result '{entry['result']}'. Use passed, failed, or not_run."
            ) from error
        parsed.append(
            ReportedCheck(name=str(entry["name"]), result=outcome, note=str(entry.get("note", "")))
        )
    return tuple(parsed)


def _parse_state(raw: str | None) -> TaskState | None:
    if raw is None or not raw.strip():
        return None
    try:
        return TaskState(raw.strip())
    except ValueError as error:
        allowed = ", ".join(item.value for item in TaskState)
        raise ToolError(f"Unknown task state '{raw}'. Use one of: {allowed}.") from error
