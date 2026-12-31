"""The web address that imports a run file into a project."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from research_bridge_server.core.clock import current_time
from research_bridge_server.core.dependencies import CurrentPerson, RequestTransaction
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.run_ingestion.import_service import (
    ImportOptions,
    ImportSummary,
    RunImportService,
)
from research_bridge_server.run_ingestion.service import RunIngestion, RunSource
from research_bridge_server.run_ingestion.uploads import read_uploaded_file
from research_bridge_server.runs.dependencies import Runs

router = APIRouter(prefix="/api", tags=["runs"])


class ImportRunsQuery(BaseModel):
    """How to read the file. `settings` and `results` name columns, separated by commas."""

    preview: bool = False
    filename: str = ""
    ticket: str | None = None
    experiment: str | None = None
    settings: str = ""
    results: str = ""

    def to_options(self) -> ImportOptions:
        """Return the options that the import understands."""
        return ImportOptions(
            preview=self.preview,
            ticket=self.ticket or None,
            experiment=self.experiment or None,
            setting_columns=_split_columns(self.settings),
            result_columns=_split_columns(self.results),
        )


def import_service(
    project_id: str,
    request: Request,
    transaction: RequestTransaction,
    person: CurrentPerson,
    projects: Projects,
    runs: Runs,
) -> RunImportService:
    """Give the route what an import into this project needs."""
    source = RunSource(
        person.organization_id, project_id, person.id, request.app.state.run_listeners
    )
    ingestion = RunIngestion(transaction, source, current_time(request))
    return RunImportService(project_id, projects, runs, ingestion)


@router.post("/projects/{project_id}/runs/import")
async def import_runs(
    request: Request,
    imports: Annotated[RunImportService, Depends(import_service)],
    query: Annotated[ImportRunsQuery, Query()],
) -> ImportSummary:
    """Import one .rbrun, .jsonl, or .csv run file into a project."""
    name, data = read_uploaded_file(
        request.headers.get("content-type", ""),
        await request.body(),
        query.filename.strip() or request.headers.get("x-filename", ""),
    )
    # In a thread: a large file must not stop every other request.
    return await run_in_threadpool(imports.import_file, name, data, query.to_options())


def _split_columns(text: str) -> tuple[str, ...]:
    return tuple(name.strip() for name in text.split(",") if name.strip())
