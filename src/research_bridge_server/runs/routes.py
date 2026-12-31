"""The web addresses of runs."""

import json
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel

from research_bridge_server.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.routes import Projects
from research_bridge_server.runs.imports import (
    ImportOptions,
    ImportScope,
    import_run_file,
    read_uploaded_file,
)
from research_bridge_server.runs.inputs import CorrectResult, InvalidateRun, NewRun
from research_bridge_server.runs.models import (
    NumberSource,
    ResultRange,
    ResultVersion,
    Run,
    RunComparison,
    RunEvent,
    RunFile,
    RunResultRecord,
    RunState,
    RunWarning,
    SeriesPoint,
)
from research_bridge_server.runs.notebook import build_notebook
from research_bridge_server.runs.scoring import delete_run_answers, list_run_answers
from research_bridge_server.runs.service import RunService

router = APIRouter(prefix="/api", tags=["runs"])


class ResultVersionAnswer(BaseModel):
    """One version of a run result."""

    value: str
    source: NumberSource
    reason: str | None
    at: datetime

    @classmethod
    def of(cls, version: ResultVersion) -> "ResultVersionAnswer":
        """Build the answer for one result version."""
        return cls(
            value=version.value,
            source=version.source,
            reason=version.reason,
            at=version.at,
        )


class ResultRangeAnswer(BaseModel):
    """Range or Wilson interval for a run result."""

    kind: str
    low: float
    high: float
    note: str

    @classmethod
    def of(cls, result_range: ResultRange) -> "ResultRangeAnswer":
        """Build the answer for a result range."""
        return cls(
            kind=result_range.kind,
            low=result_range.low,
            high=result_range.high,
            note=result_range.note,
        )


class RunResultAnswer(BaseModel):
    """A result of a run as returned by the API."""

    id: str
    name: str
    value: str
    unit: str | None
    source: NumberSource
    versions: list[ResultVersionAnswer]
    range: ResultRangeAnswer | None
    run_count: int

    @classmethod
    def of(cls, result: RunResultRecord) -> "RunResultAnswer":
        """Build the answer for a run result."""
        return cls(
            id=result.id,
            name=result.name,
            value=result.value,
            unit=result.unit,
            source=result.source,
            versions=[ResultVersionAnswer.of(v) for v in result.versions],
            range=ResultRangeAnswer.of(result.range) if result.range is not None else None,
            run_count=result.run_count,
        )


class RunFileAnswer(BaseModel):
    """File metadata attached to a run."""

    id: str
    name: str
    size: int
    sha256: str
    place: str
    created_at: datetime

    @classmethod
    def of(cls, item: RunFile) -> "RunFileAnswer":
        """Build the answer for a run file."""
        return cls(
            id=item.id,
            name=item.name,
            size=item.size,
            sha256=item.sha256,
            place=item.place,
            created_at=item.created_at,
        )


class RunAnswer(BaseModel):
    """A run as the web app shows it."""

    id: str
    number: int
    state: RunState
    ticket: str | None
    experiment: str | None
    commit: str | None
    has_uncommitted_changes: bool
    changed_files: list[str]
    seed: int | None
    settings: dict[str, Any]
    environment: dict[str, Any]
    computer: str | None
    started_at: datetime
    ended_at: datetime | None
    last_signal_at: datetime
    results: list[RunResultAnswer]
    files: list[RunFileAnswer]
    warnings: list[RunWarning]
    sent_by: NumberSource
    invalidated_reason: str | None = None
    recount: dict[str, Any] | None = None

    @classmethod
    def of(cls, run: Run) -> "RunAnswer":
        """Build the answer for a run."""
        return cls(
            id=run.id,
            number=run.number,
            state=run.state,
            ticket=run.ticket,
            experiment=run.experiment,
            commit=run.commit,
            has_uncommitted_changes=run.has_uncommitted_changes,
            changed_files=list(run.changed_files),
            seed=run.seed,
            settings=run.settings,
            environment=run.environment,
            computer=run.computer,
            started_at=run.started_at,
            ended_at=run.ended_at,
            last_signal_at=run.last_signal_at,
            results=[RunResultAnswer.of(r) for r in run.results],
            files=[RunFileAnswer.of(f) for f in run.files],
            warnings=list(run.warnings),
            sent_by=run.sent_by,
            invalidated_reason=run.invalidated_reason,
            recount=run.recount,
        )


class RunEventAnswer(BaseModel):
    """One event of a run."""

    id: str
    run_id: str
    number: int
    kind: str
    name: str | None
    step: int | None
    value: float | None
    payload: dict[str, Any]
    at: datetime

    @classmethod
    def of(cls, event: RunEvent) -> "RunEventAnswer":
        """Build the answer for a run event."""
        return cls(
            id=event.id,
            run_id=event.run_id,
            number=event.number,
            kind=event.kind,
            name=event.name,
            step=event.step,
            value=event.value,
            payload=event.payload,
            at=event.at,
        )


class SeriesPointAnswer(BaseModel):
    """One point in a downsampled metric series."""

    number: int
    step: int | None
    value: float
    at: datetime

    @classmethod
    def of(cls, point: SeriesPoint) -> "SeriesPointAnswer":
        """Build the answer for one series point."""
        return cls(number=point.number, step=point.step, value=point.value, at=point.at)


class ExcludedRunAnswer(BaseModel):
    """A not_valid run excluded from comparison averages."""

    id: str
    number: int
    state: RunState
    reason: str | None


class ComparedRunRowAnswer(BaseModel):
    """One row in a comparison answer."""

    id: str
    number: int
    state: RunState
    commit: str | None
    seed: int | None
    settings: dict[str, Any]
    results: dict[str, str | None]


class RunComparisonAnswer(BaseModel):
    """Side-by-side comparison of runs."""

    runs: list[ComparedRunRowAnswer]
    result_columns: list[str]
    differing_settings: dict[str, dict[str, Any]]
    averages: dict[str, float | None]
    excluded_runs: list[ExcludedRunAnswer]

    @classmethod
    def of(cls, comparison: RunComparison) -> "RunComparisonAnswer":
        """Build the answer for a run comparison."""
        return cls(
            runs=[
                ComparedRunRowAnswer(
                    id=row.id,
                    number=row.number,
                    state=row.state,
                    commit=row.commit,
                    seed=row.seed,
                    settings=row.settings,
                    results=row.results,
                )
                for row in comparison.runs
            ],
            result_columns=list(comparison.result_columns),
            differing_settings=comparison.differing_settings,
            averages=comparison.averages,
            excluded_runs=[
                ExcludedRunAnswer(
                    id=item.id,
                    number=item.number,
                    state=item.state,
                    reason=item.reason,
                )
                for item in comparison.excluded_runs
            ],
        )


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


@router.get("/runs/{run_id}/answers")
def get_run_answers(
    run_id: str,
    runs: Runs,
    transaction: RequestTransaction,
    person: CurrentPerson,
    only: str | None = None,
) -> list[dict[str, Any]]:
    """List private answers for a run, optionally filtered to repeated, wrong, or missing."""
    runs.find(run_id)
    return list_run_answers(transaction, person.organization_id, run_id, only=only)


@router.delete("/runs/{run_id}/answers", status_code=204)
def remove_run_answers(
    run_id: str,
    runs: Runs,
    transaction: RequestTransaction,
    person: CurrentPerson,
) -> Response:
    """Delete private answers for a run. The score and recount summary remain."""
    runs.find(run_id)
    delete_run_answers(transaction, person.organization_id, run_id)
    return Response(status_code=204)


@router.post("/projects/{project_id}/runs/import")
async def import_runs(  # noqa: PLR0913, PLR0917
    project_id: str,
    request: Request,
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    runs: Runs,
    preview: bool = False,
    filename: str = "",
    ticket: str | None = None,
    experiment: str | None = None,
    settings: str = "",
    results: str = "",
) -> dict[str, Any]:
    """Import one .rbrun, .jsonl, or .csv run file into a project."""
    name, data = await read_uploaded_file(request, fallback_name=filename)
    scope = ImportScope(
        connection=transaction,
        person=person,
        project_id=project_id,
        now=now,
        projects=projects,
        runs=runs,
    )
    options = ImportOptions(
        preview=preview,
        ticket=ticket or None,
        experiment=experiment or None,
        setting_columns=tuple(c.strip() for c in settings.split(",") if c.strip()),
        result_columns=tuple(c.strip() for c in results.split(",") if c.strip()),
    )
    return import_run_file(scope, name, data, options)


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
