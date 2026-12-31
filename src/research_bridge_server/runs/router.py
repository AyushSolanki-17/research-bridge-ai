"""The web addresses of runs."""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.router import Projects
from research_bridge_server.runs.answers import (
    RunAnswer,
    RunComparisonAnswer,
    RunEventAnswer,
    SeriesPointAnswer,
)
from research_bridge_server.runs.notebook import build_notebook
from research_bridge_server.runs.schemas import CorrectResult, InvalidateRun, NewRun
from research_bridge_server.runs.service import RunService

router = APIRouter(prefix="/api", tags=["runs"])


def run_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
) -> RunService:
    """Give a route, or another area, the service for this request."""
    return RunService(transaction, person, now, projects)


type Runs = Annotated[RunService, Depends(run_service)]


@router.get("/projects/{project_id}/runs")
def list_runs(
    project_id: str,
    runs: Runs,
    experiment: str | None = None,
    ticket: str | None = None,
    state: str | None = None,
) -> list[RunAnswer]:
    """List runs of a project with optional filters."""
    return [
        RunAnswer.of(run)
        for run in runs.list_all(
            project_id,
            experiment_id=experiment,
            ticket_id=ticket,
            state=state,
        )
    ]


@router.post("/projects/{project_id}/runs", status_code=201)
def create_run(project_id: str, new: NewRun, runs: Runs) -> RunAnswer:
    """Record a run typed by a person."""
    return RunAnswer.of(runs.create(project_id, new))


@router.get("/projects/{project_id}/runs/compare")
def compare_runs(
    project_id: str,
    runs: Runs,
    ids: Annotated[str, Query(description="Comma-separated run IDs")] = "",
) -> RunComparisonAnswer:
    """Compare runs as rows, results as columns, and differing settings."""
    run_ids = [item.strip() for item in ids.split(",") if item.strip()]
    return RunComparisonAnswer.of(runs.compare(project_id, run_ids))


@router.get("/runs/{run_id}")
def show_run(run_id: str, runs: Runs) -> RunAnswer:
    """Return one run with its results, files, and warnings."""
    return RunAnswer.of(runs.find(run_id))


@router.get("/runs/{run_id}/events")
def list_run_events(
    run_id: str,
    runs: Runs,
    after: int | None = None,
    kind: str | None = None,
) -> list[RunEventAnswer]:
    """Return ordered events for a run."""
    return [RunEventAnswer.of(event) for event in runs.list_events(run_id, after=after, kind=kind)]


@router.get("/runs/{run_id}/series")
def run_series(run_id: str, name: str, runs: Runs) -> list[SeriesPointAnswer]:
    """Return at most 1,000 points for one metric name."""
    return [SeriesPointAnswer.of(point) for point in runs.series(run_id, name)]


@router.post("/runs/{run_id}/correct")
def correct_result(run_id: str, body: CorrectResult, runs: Runs) -> RunAnswer:
    """Add a correction version to a result with a reason."""
    return RunAnswer.of(runs.correct(run_id, body["result"], body["value"], body["reason"]))


@router.post("/runs/{run_id}/invalidate")
def invalidate_run(run_id: str, body: InvalidateRun, runs: Runs) -> RunAnswer:
    """Mark a run as not_valid with a reason."""
    return RunAnswer.of(runs.invalidate(run_id, body["reason"]))


@router.get("/projects/{project_id}/notebook")
def download_notebook(
    project_id: str,
    projects: Projects,
    ticket: str = "",
    platform: Annotated[str, Query(alias="for")] = "colab",
) -> Response:
    """Return a ready-to-run Colab or Kaggle .ipynb file without embedding any key."""
    project = projects.find(project_id)
    ticket_key = ticket.strip() or f"{project.short_name}-1"
    notebook = build_notebook(platform=platform, ticket_key=ticket_key)
    filename = f"{ticket_key.lower()}-{platform.lower()}.ipynb"
    return Response(
        content=json.dumps(notebook, indent=2),
        media_type="application/x-ipynb+json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
