"""The MCP tools that agents use on their tasks. The docstrings are what agents read."""

from collections.abc import Sequence

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from research_bridge_server.agent_tasks.dependencies import build_agent_task_services
from research_bridge_server.agent_tasks.models import (
    AgentTask,
    CheckResult,
    ReportedCheck,
    TaskState,
    WorkReport,
)
from research_bridge_server.agent_tasks.usage_hook import ReportedUsage, save_reported_usage
from research_bridge_server.agent_tasks.work_service import AgentWorkService
from research_bridge_server.mcp.tool_calls import OpenCall, ToolCall


def register_task_tools(mcp: MCPServer, open_call: OpenCall) -> None:
    """Add every task tool to the server."""
    _register_reading(mcp, open_call)
    _register_working(mcp, open_call)
    _register_finishing(mcp, open_call)


def _work(call: ToolCall) -> AgentWorkService:
    return build_agent_task_services(call.connection, call.caller, call.now).work


def _register_reading(mcp: MCPServer, open_call: OpenCall) -> None:
    @mcp.tool()
    def list_tasks(project_id: str | None = None, state: str | None = None) -> dict[str, object]:
        """List tasks visible to this agent, optionally filtered by project or state."""
        wanted = _parse_state(state)
        with open_call() as call:
            queue = build_agent_task_services(call.connection, call.caller, call.now).queue
            tasks = queue.list_queue(project_id=project_id, state=wanted)
            return {"tasks": [_task_entry(task) for task in tasks]}

    @mcp.tool()
    def read_task(task_id: str, attempt_id: str | None = None) -> dict[str, object]:
        """Read only what this task needs: goal, checks, reason, repository, and latest comment.

        Send the attempt_id from take_task if you hold the task, so the person sees you are alive.
        """
        with open_call() as call:
            return _work(call).read(task_id, attempt_id)


def _register_working(mcp: MCPServer, open_call: OpenCall) -> None:
    @mcp.tool()
    def take_task(task_id: str, agent: str, model: str, computer: str = "") -> dict[str, object]:
        """Take a queued task with your agent name and exact model.

        Keep the attempt_id in the answer. Every later call about this task needs it.
        """
        with open_call() as call:
            return _work(call).take(task_id, agent=agent, model=model, computer=computer)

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
        with open_call() as call:
            return _work(call).add_progress(
                task_id,
                attempt_id,
                note,
                runs=runs or (),
                changed_files=changed_files or (),
                commits=commits or (),
            )

    @mcp.tool()
    def ask_question(task_id: str, attempt_id: str, question: str) -> dict[str, object]:
        """Pause your task with a question. Their answer arrives on your next call."""
        with open_call() as call:
            return _work(call).ask(task_id, attempt_id, question)


def _register_finishing(mcp: MCPServer, open_call: OpenCall) -> None:
    _register_give_back(mcp, open_call)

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
        usage: dict[str, object] | None = None,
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
        with open_call() as call:
            result = _work(call).report(
                task_id, attempt_id, report, changed_files=changed_files or ()
            )
            if usage:
                save_reported_usage(call, task_id, attempt_id, _parse_usage(usage))
            return result


def _register_give_back(mcp: MCPServer, open_call: OpenCall) -> None:
    @mcp.tool()
    def give_back_task(task_id: str, attempt_id: str, reason: str = "") -> dict[str, object]:
        """Return a task you hold back to the queue."""
        with open_call() as call:
            return _work(call).give_back(task_id, attempt_id, reason)


def _parse_usage(raw: dict[str, object]) -> ReportedUsage:
    minutes = raw.get("minutes")
    tokens_in = raw.get("tokens_in")
    tokens_out = raw.get("tokens_out")
    cost_amount = raw.get("cost_amount")
    cost_currency = raw.get("cost_currency")
    return ReportedUsage(
        minutes=float(minutes) if isinstance(minutes, (int, float)) else None,
        tokens_in=int(tokens_in) if isinstance(tokens_in, int) else None,
        tokens_out=int(tokens_out) if isinstance(tokens_out, int) else None,
        cost_amount=float(cost_amount) if isinstance(cost_amount, (int, float)) else None,
        cost_currency=str(cost_currency) if cost_currency is not None else None,
        billing_kind=str(raw.get("billing_kind") or "unknown"),
    )


def _task_entry(task: AgentTask) -> dict[str, object]:
    return {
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


def _parse_checks(raw_checks: Sequence[object]) -> tuple[ReportedCheck, ...]:
    parsed: list[ReportedCheck] = []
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
