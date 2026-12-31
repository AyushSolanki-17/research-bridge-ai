"""Imports a file of runs into one project. Importing it twice adds nothing."""

import hashlib
import json
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from research_bridge_server.projects.service import ProjectService
from research_bridge_server.run_ingestion.archive import read_events_file
from research_bridge_server.run_ingestion.exceptions import FileUnusable
from research_bridge_server.run_ingestion.file_reader import (
    FileContent,
    read_csv_table,
    read_events,
    read_json_table,
)
from research_bridge_server.run_ingestion.service import RunIngestion
from research_bridge_server.runs.exceptions import RunInvalid
from research_bridge_server.runs.models import NumberSource
from research_bridge_server.runs.new_run_rules import CheckedRun, check_new_run
from research_bridge_server.runs.schemas import CreateRunResultRequest
from research_bridge_server.runs.service import RunService

_TABLES: dict[str, Callable[[bytes], FileContent]] = {
    "csv": read_csv_table,
    "jsonl": read_json_table,
}


@dataclass(frozen=True, slots=True)
class ImportOptions:
    """Whether to only look, and which columns of a table are settings and results."""

    preview: bool = False
    ticket: str | None = None
    experiment: str | None = None
    setting_columns: tuple[str, ...] = ()
    result_columns: tuple[str, ...] = ()

    @property
    def columns(self) -> tuple[str, ...]:
        """Every column that is used."""
        return (*self.setting_columns, *self.result_columns)


@dataclass(frozen=True, slots=True)
class ImportSummary:
    """What an import did, or would do."""

    kind: str
    preview: bool
    new: int
    already_there: int
    columns: Sequence[str]
    errors: Sequence[dict[str, Any]]


class RunImportService:
    """Imports files into one project, inside one transaction."""

    def __init__(
        self, project_id: str, projects: ProjectService, runs: RunService, ingestion: RunIngestion
    ) -> None:
        self._project_id = project_id
        self._projects = projects
        self._runs = runs
        self._ingestion = ingestion

    def import_file(self, name: str, data: bytes, options: ImportOptions) -> ImportSummary:
        """Import one .rbrun, .jsonl or .csv file. Raises FileUnusable or ProjectNotFound."""
        self._projects.find(self._project_id)
        kind = name.lower().rpartition(".")[2]
        if kind == "rbrun":
            return self._import_events(read_events(read_events_file(data)), preview=options.preview)
        if kind in _TABLES:
            return self._import_table(kind, _TABLES[kind](data), options)
        raise FileUnusable("Unsupported file type. Upload a .rbrun, .jsonl, or .csv file.")

    def _import_events(self, content: FileContent, *, preview: bool) -> ImportSummary:
        if preview:
            known = self._ingestion.count_known(content.lines)
            return ImportSummary(
                "rbrun", preview, len(content.lines) - known, known, (), content.errors
            )
        summary = self._ingestion.save(content.lines, skip_refused=True)
        for line, message in summary.errors:
            content.refuse(line, message)
        return ImportSummary(
            "rbrun", preview, summary.accepted, summary.duplicates, (), content.errors
        )

    def _import_table(
        self, kind: str, content: FileContent, options: ImportOptions
    ) -> ImportSummary:
        if not options.columns or not content.columns:
            # The person has not chosen the columns yet.
            return ImportSummary(kind, True, len(content.lines), 0, content.columns, content.errors)
        missing = [name for name in options.columns if name not in set(content.columns)]
        if missing:
            raise FileUnusable(f"Unknown column(s): {', '.join(missing)}.")

        there = self._runs.import_fingerprints(self._project_id)
        new_runs: list[CheckedRun] = []
        already = 0
        times_in_file: Counter[str] = Counter()
        for line, row in content.lines:
            settings, results = _split_row(row, options)
            fingerprint = _fingerprint(self._project_id, options, settings, results)
            # Equal rows of one file are different runs: two repeats can give the same numbers.
            times_in_file[fingerprint] += 1
            if times_in_file[fingerprint] > 1:
                fingerprint = f"{fingerprint}-{times_in_file[fingerprint]}"
            if fingerprint in there:
                already += 1
                continue
            try:
                new_runs.append(_check_row(options, settings, results, fingerprint))
            except RunInvalid as error:
                content.refuse(line, str(error))
        if new_runs and not options.preview:
            self._runs.create_all(self._project_id, new_runs)
        return ImportSummary(
            kind, options.preview, len(new_runs), already, content.columns, content.errors
        )


def _split_row(
    row: dict[str, Any], options: ImportOptions
) -> tuple[dict[str, Any], list[CreateRunResultRequest]]:
    settings = {name: row[name] for name in options.setting_columns if name in row}
    results: list[CreateRunResultRequest] = [
        {"name": name, "value": row[name], "source": NumberSource.TYPED_BY_PERSON}
        for name in options.result_columns
        if row.get(name) not in (None, "")
    ]
    return settings, results


def _check_row(
    options: ImportOptions,
    settings: dict[str, Any],
    results: list[CreateRunResultRequest],
    fingerprint: str,
) -> CheckedRun:
    return check_new_run(
        {
            "ticket": options.ticket,
            "experiment": options.experiment,
            "settings": settings,
            "environment": {"import_fingerprint": fingerprint},
            "results": results,
            "sent_by": NumberSource.TYPED_BY_PERSON,
        }
    )


def _fingerprint(
    project_id: str,
    options: ImportOptions,
    settings: dict[str, Any],
    results: list[CreateRunResultRequest],
) -> str:
    canonical = json.dumps(
        {
            "project_id": project_id,
            "ticket": options.ticket,
            "experiment": options.experiment,
            "settings": settings,
            "results": results,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return str(uuid5(NAMESPACE_URL, f"research-bridge:import:{digest}"))
