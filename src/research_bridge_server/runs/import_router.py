"""The web address that imports a run file into a project."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.router import Projects
from research_bridge_server.runs.imports import ImportOptions, ImportScope, import_run_file
from research_bridge_server.runs.router import Runs
from research_bridge_server.runs.uploads import read_uploaded_file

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


def import_scope(
    project_id: str,
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    runs: Runs,
) -> ImportScope:
    """Give the route what an import into this project needs."""
    return ImportScope(
        connection=transaction,
        person=person,
        project_id=project_id,
        now=now,
        projects=projects,
        runs=runs,
    )


@router.post("/projects/{project_id}/runs/import")
async def import_runs(
    request: Request,
    scope: Annotated[ImportScope, Depends(import_scope)],
    query: Annotated[ImportRunsQuery, Query()],
) -> dict[str, Any]:
    """Import one .rbrun, .jsonl, or .csv run file into a project."""
    name, data = read_uploaded_file(
        request.headers.get("content-type", ""),
        await request.body(),
        query.filename.strip() or request.headers.get("x-filename", ""),
    )
    # In a thread: a large file must not stop every other request.
    return await run_in_threadpool(import_run_file, scope, name, data, query.to_options())


def _split_columns(text: str) -> tuple[str, ...]:
    return tuple(name.strip() for name in text.split(",") if name.strip())
