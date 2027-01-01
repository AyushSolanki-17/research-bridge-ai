"""Lists every area of the server and connects them. A new area is added here."""

from fastapi import APIRouter, Depends, FastAPI

from research_bridge_server.agent_connections.router import router as agent_connections
from research_bridge_server.agent_connections.service import revoke_tokens_of
from research_bridge_server.agent_tasks.listeners import (
    changed_files_since,
    follow_board_move,
    list_run_under_task,
    refuse_finish_with_open_work,
)
from research_bridge_server.agent_tasks.router import router as agent_tasks
from research_bridge_server.agent_tasks.task_briefing import set_decision_record_reader
from research_bridge_server.agent_tasks.tools import register_task_tools
from research_bridge_server.artifacts.decision_records import (
    read_accepted_decision_records,
    records_linked_to_decision,
)
from research_bridge_server.artifacts.decision_records_router import router as decision_records
from research_bridge_server.artifacts.display_router import router as artifact_display
from research_bridge_server.artifacts.router import router as artifacts
from research_bridge_server.artifacts.tools import register_artifact_tools
from research_bridge_server.authentication.dependencies import (
    password_accounts,
)
from research_bridge_server.authentication.router import router as authentication
from research_bridge_server.authentication.service import end_sessions_of
from research_bridge_server.claims.listeners import refuse_paper_used_as_proof
from research_bridge_server.claims.router import router as claims
from research_bridge_server.comments.router import router as comments
from research_bridge_server.core.http.status_router import router as status
from research_bridge_server.core.identity import current_person
from research_bridge_server.decisions.router import router as decisions
from research_bridge_server.epics.router import router as epics
from research_bridge_server.experiments.router import router as experiments
from research_bridge_server.github.router import router as github
from research_bridge_server.hypotheses.router import router as hypotheses
from research_bridge_server.imports.router import router as imports
from research_bridge_server.invitations.router import router as invitations
from research_bridge_server.invitations.service import cancel_links_of
from research_bridge_server.manuscripts.router import router as manuscripts
from research_bridge_server.manuscripts.timeline import paper_deadlines
from research_bridge_server.paper_search.router import router as papers
from research_bridge_server.people.router import router as people
from research_bridge_server.project_papers.router import router as project_papers
from research_bridge_server.projects.router import router as projects
from research_bridge_server.questions.router import router as questions
from research_bridge_server.run_ingestion.import_router import router as run_imports
from research_bridge_server.run_ingestion.router import router as run_receive
from research_bridge_server.run_scoring.router import router as run_answers
from research_bridge_server.runs.commit_lookup import runs_for_commit
from research_bridge_server.runs.provider import DatabaseResultProvider
from research_bridge_server.runs.router import router as runs
from research_bridge_server.script_keys.router import router as script_keys
from research_bridge_server.sprints.router import router as sprints
from research_bridge_server.suggestions.router import router as suggestions
from research_bridge_server.suggestions.tools import register_research_tools
from research_bridge_server.templates.router import router as templates
from research_bridge_server.templates.service import check_missing_parts
from research_bridge_server.templates.tools import register_template_tools
from research_bridge_server.tickets.router import router as tickets
from research_bridge_server.tickets.sprint_progress import TicketSprintProgress
from research_bridge_server.traceability.listeners import refuse_linked_paper
from research_bridge_server.traceability.router import router as links
from research_bridge_server.usage.router import router as usage
from research_bridge_server.work_summary.router import router as work_summary

# These decide for themselves who may enter.
OPEN_ROUTERS: tuple[APIRouter, ...] = (
    status,
    authentication,
    invitations,
    run_receive,
    artifact_display,
)

# Only for servers where people sign in with a password.
PASSWORD_ROUTERS: tuple[APIRouter, ...] = (people,)

SIGNED_IN_ROUTERS: tuple[APIRouter, ...] = (
    papers,
    work_summary,
    projects,
    tickets,
    sprints,
    questions,
    hypotheses,
    decisions,
    project_papers,
    experiments,
    claims,
    manuscripts,
    epics,
    links,
    runs,
    run_imports,
    run_answers,
    script_keys,
    comments,
    agent_connections,
    agent_tasks,
    suggestions,
    github,
    artifacts,
    decision_records,
    templates,
    usage,
    imports,
)

AGENT_TOOLS = (
    register_task_tools,
    register_research_tools,
    register_artifact_tools,
    register_template_tools,
)


def add_routes(app: FastAPI) -> None:
    """Add the web addresses of every area, each behind the right door."""
    for router in OPEN_ROUTERS:
        app.include_router(router)
    for router in PASSWORD_ROUTERS:
        app.include_router(router, dependencies=[Depends(password_accounts)])
    for router in SIGNED_IN_ROUTERS:
        app.include_router(router, dependencies=[Depends(current_person)])


def connect_areas(app: FastAPI) -> None:
    """Tell each area who listens to it, so that areas need not import each other."""
    app.state.access_listeners = (end_sessions_of, cancel_links_of, revoke_tokens_of)
    app.state.after_ticket_move = (follow_board_move,)
    app.state.run_listeners = (list_run_under_task,)
    app.state.paper_delete_guards = (refuse_linked_paper, refuse_paper_used_as_proof)
    app.state.result_provider = DatabaseResultProvider
    app.state.sprint_progress = TicketSprintProgress
    app.state.sprint_finish_guards = (refuse_finish_with_open_work,)
    app.state.timeline_sources = (paper_deadlines,)
    app.state.runs_by_commit = runs_for_commit
    app.state.missing_parts_checker = check_missing_parts
    app.state.guide_changed_files = changed_files_since
    app.state.decision_records_for_decision = records_linked_to_decision
    set_decision_record_reader(read_accepted_decision_records)
