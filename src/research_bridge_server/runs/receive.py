"""Receives OTLP/HTTP JSON run events from scripts and packed .rbrun files."""

import inspect
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from ipaddress import ip_address
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Column, Connection, MetaData, Table, Text, and_, func, select

from research_bridge_server.database.connection import transaction
from research_bridge_server.dependencies import current_time
from research_bridge_server.error_answers import error_answer
from research_bridge_server.keys.models import (
    MAX_EVENTS_PER_RUN,
    MAX_REQUEST_BYTES,
    RECEIVING_PATH,
    KeyRateLimiter,
    extract_bearer_token,
)
from research_bridge_server.keys.service import verify_script_key
from research_bridge_server.runs.models import NumberSource
from research_bridge_server.runs.scoring import record_predictions_and_recount
from research_bridge_server.runs.store import RunStore

logger = logging.getLogger(__name__)
router = APIRouter(tags=["run-receive"])

_rate_limiter = KeyRateLimiter()

_metadata = MetaData()

_projects = Table(
    "projects",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("short_name", Text),
)

_tickets = Table(
    "tickets",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("number", Text),
)

_experiments = Table(
    "experiments",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
)

_events_table = Table(
    "run_event",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("run_id", Text),
)


@dataclass(frozen=True, slots=True)
class IngestSummary:
    """Counts returned after ingesting a batch of events."""

    accepted: int
    duplicates: int
    errors: tuple[str, ...]
    status_code: int = 200


def parse_otlp_events(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract normalized event dicts from an OTLP ExportLogsServiceRequest JSON body."""
    events: list[dict[str, Any]] = []
    for resource_log in payload.get("resourceLogs", []) or []:
        if not isinstance(resource_log, dict):
            continue
        for scope_log in resource_log.get("scopeLogs", []) or []:
            if not isinstance(scope_log, dict):
                continue
            for record in scope_log.get("logRecords", []) or []:
                if not isinstance(record, dict):
                    continue
                event = _record_to_event(record)
                if event is not None:
                    events.append(event)
    return events


def _record_to_event(record: dict[str, Any]) -> dict[str, Any] | None:
    event: dict[str, Any] = {}
    body = record.get("body")
    if isinstance(body, dict) and isinstance(body.get("stringValue"), str):
        try:
            parsed = json.loads(body["stringValue"])
            if isinstance(parsed, dict):
                event.update(parsed)
        except ValueError:
            pass
    for attr in record.get("attributes", []) or []:
        if not isinstance(attr, dict):
            continue
        key = attr.get("key")
        value = attr.get("value")
        if isinstance(key, str) and isinstance(value, dict) and key not in event:
            event[key] = _decode_otlp_value(value)
    if "run_id" not in event or "number" not in event or "kind" not in event:
        return None
    return event


def _decode_otlp_value(value: dict[str, Any]) -> str | int | float | bool | None:
    if "stringValue" in value:
        return str(value["stringValue"])
    if "intValue" in value:
        return int(value["intValue"])
    if "doubleValue" in value:
        return float(value["doubleValue"])
    if "boolValue" in value:
        return bool(value["boolValue"])
    return None


def _resolve_target(
    connection: Connection,
    organization_id: str,
    target: str,
    allowed_project_id: str | None,
) -> tuple[str, str | None, str | None] | None:
    """Resolve a ticket key (e.g. LDM-13), ticket ID, or experiment ID."""
    clean = target.strip()
    if not clean:
        return None
    ticket_row = _find_ticket_by_id_or_key(connection, organization_id, clean)
    if ticket_row is not None:
        proj_id, ticket_id = ticket_row
        if allowed_project_id is not None and proj_id != allowed_project_id:
            return ("__forbidden__", None, None)
        return proj_id, ticket_id, None
    exp_row = connection.execute(
        select(_experiments.c.project_id, _experiments.c.id)
        .where(_experiments.c.organization_id == organization_id)
        .where(_experiments.c.id == clean)
    ).first()
    if exp_row is not None:
        proj_id = str(exp_row.project_id)
        if allowed_project_id is not None and proj_id != allowed_project_id:
            return ("__forbidden__", None, None)
        return proj_id, None, str(exp_row.id)
    return None


def _find_ticket_by_id_or_key(
    connection: Connection, organization_id: str, target: str
) -> tuple[str, str] | None:
    by_id = connection.execute(
        select(_tickets.c.project_id, _tickets.c.id)
        .where(_tickets.c.organization_id == organization_id)
        .where(_tickets.c.id == target)
    ).first()
    if by_id is not None:
        return str(by_id.project_id), str(by_id.id)
    if "-" not in target:
        return None
    short_name, num_text = target.rsplit("-", 1)
    if not num_text.isdigit():
        return None
    found = connection.execute(
        select(_tickets.c.project_id, _tickets.c.id)
        .join(
            _projects,
            and_(
                _projects.c.id == _tickets.c.project_id,
                _projects.c.organization_id == _tickets.c.organization_id,
            ),
        )
        .where(_tickets.c.organization_id == organization_id)
        .where(func.upper(_projects.c.short_name) == short_name.upper())
        .where(_tickets.c.number == int(num_text))
    ).first()
    return (str(found.project_id), str(found.id)) if found is not None else None


def _event_time(event: dict[str, Any], fallback: datetime) -> datetime:
    raw = event.get("ts")
    if isinstance(raw, (int, float)) and raw > 0:
        return datetime.fromtimestamp(float(raw), tz=UTC)
    return fallback


@dataclass(frozen=True, slots=True)
class IngestContext:
    """Scope and actor for one ingest call."""

    organization_id: str
    allowed_project_id: str | None
    now: datetime
    created_by: str


def _ensure_run_exists(
    connection: Connection,
    store: RunStore,
    event: dict[str, Any],
    context: IngestContext,
) -> tuple[str | None, str | None]:
    """Return (project_id, error_or_None) after ensuring the run row exists."""
    run_id = str(event["run_id"])
    existing = store.find_run_row(run_id)
    if existing is not None:
        if (
            context.allowed_project_id is not None
            and existing.project_id != context.allowed_project_id
        ):
            return None, "forbidden"
        return str(existing.project_id), None

    target = str(event.get("target", "")).strip()
    if not target:
        return None, f"Event {event['number']} for unknown run {run_id} has no target."
    resolved = _resolve_target(
        connection, context.organization_id, target, context.allowed_project_id
    )
    if resolved is None:
        return None, f"Target {target!r} was not found."
    if resolved[0] == "__forbidden__":
        return None, "forbidden"
    project_id, ticket_id, experiment_id = resolved
    at = _event_time(event, context.now)
    store.add_run(
        {
            "id": run_id,
            "project_id": project_id,
            "number": store.next_number(project_id),
            "state": "running",
            "ticket_id": ticket_id,
            "experiment_id": experiment_id,
            "commit": event.get("commit"),
            "has_uncommitted_changes": bool(event.get("has_uncommitted_changes", False)),
            "changed_files": list(event.get("changed_files") or []),
            "seed": event.get("seed"),
            "settings": dict(event.get("settings") or {}),
            "environment": dict(event.get("environment") or {}),
            "computer": event.get("computer"),
            "sent_by": NumberSource.SENT_BY_SCRIPT.value,
            "started_at": at,
            "ended_at": None,
            "last_signal_at": at,
            "created_by": context.created_by,
            "created_at": context.now,
        }
    )
    return project_id, None


def _apply_event_side_effects(
    connection: Connection,
    store: RunStore,
    project_id: str,
    event: dict[str, Any],
    context: IngestContext,
) -> None:
    run_id = str(event["run_id"])
    at = _event_time(event, context.now)
    kind = str(event["kind"])
    if kind == "finish":
        store.update_run_signal(run_id, last_signal_at=at, state="finished", ended_at=at)
        return
    if kind == "fail":
        store.update_run_signal(run_id, last_signal_at=at, state="failed", ended_at=at)
        return
    store.update_run_signal(run_id, last_signal_at=at)
    if kind == "result" and event.get("name") is not None and "value" in event:
        _record_result_event(store, project_id, run_id, event, at)
    elif kind == "predictions":
        record_predictions_and_recount(
            connection, context.organization_id, project_id, run_id, event, at
        )
    elif kind == "file" and event.get("name") and event.get("sha256"):
        store.add_file(
            {
                "id": str(uuid4()),
                "project_id": project_id,
                "run_id": run_id,
                "name": str(event["name"]),
                "size": int(event.get("size", 0)),
                "sha256": str(event["sha256"]),
                "place": str(event.get("place", "")),
                "created_at": at,
            }
        )


def _record_result_event(
    store: RunStore, project_id: str, run_id: str, event: dict[str, Any], at: datetime
) -> None:
    name = str(event["name"]).strip()
    value_text = str(event["value"])
    existing = store.find_result_row(run_id, name, lock=True)
    if existing is None:
        result_id = str(uuid4())
        store.add_result_with_version(
            {
                "id": result_id,
                "project_id": project_id,
                "run_id": run_id,
                "name": name,
                "value": value_text,
                "unit": event.get("unit"),
                "source": NumberSource.SENT_BY_SCRIPT.value,
                "correct_count": event.get("correct_count"),
                "total_count": event.get("total_count"),
                "updated_at": at,
            },
            {
                "id": str(uuid4()),
                "result_id": result_id,
                "version_number": 1,
                "value": value_text,
                "source": NumberSource.SENT_BY_SCRIPT.value,
                "reason": "Sent by script",
                "at": at,
            },
        )
    elif existing.value != value_text:
        store.add_result_version(
            result_id=str(existing.id),
            version_id=str(uuid4()),
            value=value_text,
            source=NumberSource.SENT_BY_SCRIPT.value,
            reason="Updated by script",
            at=at,
        )


def ingest_events(
    connection: Connection,
    organization_id: str,
    events: Sequence[dict[str, Any]],
    *,
    allowed_project_id: str | None,
    now: datetime,
    created_by: str,
) -> IngestSummary:
    """Ingest normalized run events idempotently using (run_id, number) uniqueness."""
    store = RunStore(connection, organization_id)
    accepted = 0
    duplicates = 0
    errors: list[str] = []
    event_counts: dict[str, int] = {}

    for event in events:
        run_id = str(event["run_id"])
        number = int(event["number"])
        kind = str(event["kind"])
        at = _event_time(event, now)

        context = IngestContext(
            organization_id=organization_id,
            allowed_project_id=allowed_project_id,
            now=now,
            created_by=created_by,
        )
        project_id, err = _ensure_run_exists(connection, store, event, context)
        if err == "forbidden":
            return IngestSummary(
                accepted=accepted,
                duplicates=duplicates,
                errors=("This script key cannot send runs to another project.",),
                status_code=403,
            )
        if project_id is None:
            errors.append(err or f"Event {number} could not be saved.")
            continue

        count = event_counts.get(run_id)
        if count is None:
            count = int(
                connection.scalar(
                    select(func.count(_events_table.c.id))
                    .where(_events_table.c.organization_id == organization_id)
                    .where(_events_table.c.run_id == run_id)
                )
                or 0
            )
        if count >= MAX_EVENTS_PER_RUN:
            return IngestSummary(
                accepted=accepted,
                duplicates=duplicates,
                errors=(
                    "This run reached the 2,000,000 event limit. "
                    "Log less often or start a new run.",
                ),
                status_code=429,
            )

        raw_val = event.get("value")
        numeric_value = float(raw_val) if isinstance(raw_val, (int, float)) else None
        inserted = store.insert_event_if_new(
            {
                "id": str(uuid4()),
                "project_id": project_id,
                "run_id": run_id,
                "number": number,
                "kind": kind,
                "name": str(event["name"]) if event.get("name") is not None else None,
                "step": int(event["step"]) if isinstance(event.get("step"), int) else None,
                "value": numeric_value,
                "payload": dict(event),
                "at": at,
            }
        )
        if not inserted:
            duplicates += 1
            continue
        event_counts[run_id] = count + 1
        accepted += 1
        _apply_event_side_effects(connection, store, project_id, event, context)

    return IngestSummary(accepted=accepted, duplicates=duplicates, errors=tuple(errors))


def _is_loopback(request: Request) -> bool:
    if request.client is None:
        return False
    try:
        return ip_address(request.client.host).is_loopback
    except ValueError:
        return False


def _now_from_app(request: Request) -> datetime:
    override = request.app.dependency_overrides.get(current_time)
    if override is not None:
        return override()  # type: ignore[no-any-return]
    return current_time()


def _authenticate_sender(
    request: Request, connection: Connection, now: datetime
) -> tuple[str, str | None, str, str] | JSONResponse:
    """Return (organization_id, allowed_project_id, created_by, rate_bucket) or error response."""
    token = extract_bearer_token(request.headers.get("authorization"))
    client_ip = request.client.host if request.client is not None else None
    if token is not None:
        key = verify_script_key(connection, token, now=now, from_ip=client_ip)
        if key is None:
            return error_answer(
                401,
                "The script key was refused. Create a new key and try again.",
            )
        return key.organization_id, key.project_id, f"script-key:{key.id}", key.id

    accounts = request.app.state.accounts
    if getattr(accounts, "mode", None) == "personal" and _is_loopback(request):
        from research_bridge_server.accounts.person import current_person

        override = request.app.dependency_overrides.get(current_person)
        if override is not None:
            person = override(request) if inspect.signature(override).parameters else override()
        else:
            person = accounts.identify(request, None)
        if person is not None:
            return str(person.organization_id), None, str(person.id), "__local__"

    return error_answer(
        401,
        "Include Authorization: Bearer <script-key> to send runs.",
    )


def _decode_request_body(body: bytes) -> dict[str, Any] | JSONResponse:
    if len(body) > MAX_REQUEST_BYTES:
        return error_answer(413, "Request body exceeds the 5 MB limit. Send smaller batches.")
    try:
        payload = json.loads(body)
    except ValueError:
        return error_answer(422, "Request body must be valid JSON.")
    if not isinstance(payload, dict):
        return error_answer(422, "Request body must be a JSON object.")
    return payload


@router.post(RECEIVING_PATH)
async def receive_otlp_logs(request: Request) -> JSONResponse:
    """Receive run events encoded as OTLP/HTTP JSON."""
    payload = _decode_request_body(await request.body())
    if isinstance(payload, JSONResponse):
        return payload

    now = _now_from_app(request)
    with transaction(request.app.state.engine) as connection:
        auth = _authenticate_sender(request, connection, now)
        if isinstance(auth, JSONResponse):
            return auth
        organization_id, allowed_project_id, created_by, rate_bucket = auth
        if not _rate_limiter.allow(rate_bucket):
            return error_answer(
                429,
                "Too many requests for this key (limit is 600 per minute). Retry shortly.",
            )
        events = parse_otlp_events(payload)
        summary = ingest_events(
            connection,
            organization_id,
            events,
            allowed_project_id=allowed_project_id,
            now=now,
            created_by=created_by,
        )
    if summary.status_code != 200:  # noqa: PLR2004
        return error_answer(summary.status_code, " ".join(summary.errors))
    return JSONResponse(
        {
            "accepted": summary.accepted,
            "duplicates": summary.duplicates,
            "errors": list(summary.errors),
        },
        status_code=200,
    )
