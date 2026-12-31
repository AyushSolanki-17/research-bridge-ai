"""Import .rbrun archives, .jsonl, and .csv run files safely in memory."""

import csv
import io
import json
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from email.parser import BytesParser
from email.policy import default as email_policy
from pathlib import PurePosixPath
from typing import Any

from fastapi import Request
from sqlalchemy import Connection

from research_bridge_server.accounts.person import Person
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.runs.errors import RunInvalid
from research_bridge_server.runs.inputs import NewRun, NewRunResult
from research_bridge_server.runs.models import NumberSource
from research_bridge_server.runs.receive import ingest_events
from research_bridge_server.runs.service import RunService
from research_bridge_server.runs.store import RunStore

MAX_UNPACKED_BYTES = 200 * 1024 * 1024
ALLOWED_ARCHIVE_FILES = frozenset({"events.jsonl", "sent.offset", "manifest.json"})
CHUNK_SIZE = 65_536


@dataclass(frozen=True, slots=True)
class ImportScope:
    """Request context for importing a run file into one project."""

    connection: Connection
    person: Person
    project_id: str
    now: datetime
    projects: ProjectService
    runs: RunService


@dataclass(frozen=True, slots=True)
class ImportOptions:
    """Query options controlling preview mode and column mapping."""

    preview: bool = False
    ticket: str | None = None
    experiment: str | None = None
    setting_columns: tuple[str, ...] = ()
    result_columns: tuple[str, ...] = ()


async def read_uploaded_file(request: Request, fallback_name: str = "") -> tuple[str, bytes]:
    """Read filename and raw bytes from multipart/form-data or raw request body."""
    content_type = request.headers.get("content-type", "")
    body = await request.body()
    if content_type.lower().startswith("multipart/form-data"):
        parsed = _extract_multipart_file(content_type, body)
        if parsed is not None:
            return parsed
        raise RunInvalid("Include one file in the multipart request.")
    filename = fallback_name.strip() or request.headers.get("x-filename", "").strip()
    if not filename:
        raise RunInvalid("Include the filename query parameter or X-Filename header.")
    return filename, body


def _extract_multipart_file(content_type: str, body: bytes) -> tuple[str, bytes] | None:
    raw = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1") + body
    message = BytesParser(policy=email_policy).parsebytes(raw)
    if not message.is_multipart():
        return None
    for part in message.iter_parts():
        filename = part.get_filename()
        if filename:
            payload = part.get_payload(decode=True)
            if isinstance(payload, bytes):
                return filename, payload
    return None


def import_run_file(
    scope: ImportScope,
    filename: str,
    data: bytes,
    options: ImportOptions,
) -> dict[str, Any]:
    """Import one .rbrun, .jsonl, or .csv file into a project."""
    scope.projects.find(scope.project_id)
    lower = filename.lower()
    if lower.endswith(".rbrun"):
        return _import_rbrun(scope, data, options)
    if lower.endswith(".csv"):
        return _import_tabular(scope, "csv", _read_csv_rows(data), options)
    if lower.endswith(".jsonl"):
        return _import_tabular(scope, "jsonl", _read_jsonl_rows(data), options)
    raise RunInvalid("Unsupported file type. Upload a .rbrun, .jsonl, or .csv file.")


def _validate_archive_entry(info: zipfile.ZipInfo) -> str:
    name = info.filename
    if "\\" in name or name.startswith("/") or name.startswith("\\"):
        raise RunInvalid(f"Archive contains an unsafe path: {name}.")
    parts = PurePosixPath(name).parts
    if not parts or ".." in parts or ":" in parts[0]:
        raise RunInvalid(f"Archive contains an unsafe path: {name}.")
    if name not in ALLOWED_ARCHIVE_FILES:
        raise RunInvalid(f"Archive contains an unknown file: {name}.")
    return name


def _read_zip_entry_bounded(
    archive: zipfile.ZipFile, info: zipfile.ZipInfo, remaining: int
) -> bytes:
    if info.file_size > remaining:
        raise RunInvalid("Archive unpacks to more than 200 MB.")
    chunks: list[bytes] = []
    read_total = 0
    with archive.open(info, "r") as handle:
        while True:
            chunk = handle.read(CHUNK_SIZE)
            if not chunk:
                break
            read_total += len(chunk)
            if read_total > remaining:
                raise RunInvalid("Archive unpacks to more than 200 MB.")
            chunks.append(chunk)
    return b"".join(chunks)


def _parse_events_jsonl(content: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for line_no, raw in enumerate(content.decode("utf-8", errors="replace").splitlines(), 1):
        stripped = raw.strip()
        if not stripped:
            continue
        try:
            item = json.loads(stripped)
        except ValueError:
            errors.append({"line": line_no, "message": "Line is not valid JSON."})
            continue
        if not isinstance(item, dict) or "run_id" not in item or "number" not in item:
            errors.append({"line": line_no, "message": "Event needs run_id and number."})
            continue
        events.append(item)
    return events, errors


def _read_rbrun_events(data: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data), "r")
    except zipfile.BadZipFile as error:
        raise RunInvalid("This .rbrun file is not a valid zip archive.") from error

    events_bytes: bytes | None = None
    total_unpacked = 0
    with archive:
        for info in archive.infolist():
            name = _validate_archive_entry(info)
            remaining = MAX_UNPACKED_BYTES - total_unpacked
            content = _read_zip_entry_bounded(archive, info, remaining)
            total_unpacked += len(content)
            if name == "events.jsonl":
                events_bytes = content

    if events_bytes is None:
        raise RunInvalid("Archive does not contain events.jsonl.")
    return _parse_events_jsonl(events_bytes)


def _import_rbrun(scope: ImportScope, data: bytes, options: ImportOptions) -> dict[str, Any]:
    events, errors = _read_rbrun_events(data)
    if options.preview:
        store = RunStore(scope.connection, scope.person.organization_id)
        already = _count_existing_events(store, events)
        return {
            "kind": "rbrun",
            "preview": True,
            "columns": [],
            "new": len(events) - already,
            "already_there": already,
            "errors": errors,
        }

    summary = ingest_events(
        scope.connection,
        scope.person.organization_id,
        events,
        allowed_project_id=scope.project_id,
        now=scope.now,
        created_by=scope.person.id,
    )
    if summary.status_code != 200:  # noqa: PLR2004
        raise RunInvalid(" ".join(summary.errors))
    for message in summary.errors:
        errors.append({"line": None, "message": message})
    return {
        "kind": "rbrun",
        "preview": False,
        "columns": [],
        "new": summary.accepted,
        "already_there": summary.duplicates,
        "errors": errors,
    }


def _count_existing_events(store: RunStore, events: Sequence[dict[str, Any]]) -> int:
    seen_runs: dict[str, set[int]] = {}
    already = 0
    for event in events:
        run_id = str(event["run_id"])
        number = int(event["number"])
        if run_id not in seen_runs:
            rows = store.list_events(run_id, limit=2_000_000)
            seen_runs[run_id] = {int(row.number) for row in rows}
        if number in seen_runs[run_id]:
            already += 1
    return already


def _read_csv_rows(
    data: bytes,
) -> tuple[list[str], list[tuple[int, dict[str, Any]]], list[dict[str, Any]]]:
    text = data.decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    columns = list(reader.fieldnames or [])
    rows: list[tuple[int, dict[str, Any]]] = []
    errors: list[dict[str, Any]] = []
    for line_no, row in enumerate(reader, start=2):
        if None in row:
            errors.append({"line": line_no, "message": "Row has more columns than header."})
            continue
        rows.append((line_no, dict(row)))
    return columns, rows, errors


def _read_jsonl_rows(
    data: bytes,
) -> tuple[list[str], list[tuple[int, dict[str, Any]]], list[dict[str, Any]]]:
    columns_seen: list[str] = []
    rows: list[tuple[int, dict[str, Any]]] = []
    errors: list[dict[str, Any]] = []
    for line_no, raw in enumerate(data.decode("utf-8", errors="replace").splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        try:
            item = json.loads(stripped)
        except ValueError:
            errors.append({"line": line_no, "message": "Line is not valid JSON."})
            continue
        if not isinstance(item, dict):
            errors.append({"line": line_no, "message": "Line must be a JSON object."})
            continue
        for key in item:
            if key not in columns_seen:
                columns_seen.append(str(key))
        rows.append((line_no, item))
    return columns_seen, rows, errors


def _import_tabular(
    scope: ImportScope,
    kind: str,
    parsed: tuple[list[str], list[tuple[int, dict[str, Any]]], list[dict[str, Any]]],
    options: ImportOptions,
) -> dict[str, Any]:
    columns, rows, errors = parsed
    has_mapping = bool(options.setting_columns or options.result_columns)
    if options.preview or not has_mapping:
        return {
            "kind": kind,
            "preview": True,
            "columns": columns,
            "new": len(rows),
            "already_there": 0,
            "errors": errors,
        }

    created = 0
    for line_no, row in rows:
        settings = {col: row[col] for col in options.setting_columns if col in row}
        results: list[NewRunResult] = [
            {
                "name": col,
                "value": row[col],
                "source": NumberSource.TYPED_BY_PERSON,
            }
            for col in options.result_columns
            if col in row and row[col] not in (None, "")
        ]
        new_run: NewRun = {
            "ticket": options.ticket,
            "experiment": options.experiment,
            "settings": settings,
            "results": results,
            "sent_by": NumberSource.TYPED_BY_PERSON,
        }
        try:
            scope.runs.create(scope.project_id, new_run)
            created += 1
        except RunInvalid as error:
            errors.append({"line": line_no, "message": str(error)})

    return {
        "kind": kind,
        "preview": False,
        "columns": columns,
        "new": created,
        "already_there": 0,
        "errors": errors,
    }
