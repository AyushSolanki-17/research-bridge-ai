"""Receives OTLP/HTTP JSON run events from scripts and packed .rbrun files."""

import inspect
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from ipaddress import ip_address
from math import isfinite
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Column, Connection, MetaData, Table, Text, and_, func, or_, select

from research_bridge_server.agents.service import link_run_to_task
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
from research_bridge_server.runs.scoring import (
    RecountScope,
    maybe_recount_after_result,
    record_predictions_and_recount,
)
from research_bridge_server.runs.store import RunStore

logger = logging.getLogger(__name__)
router = APIRouter(tags=["run-receive"])

_rate_limiter = KeyRateLimiter()

_PROTECTED_SOURCES = frozenset(
    {NumberSource.TYPED_BY_PERSON.value, NumberSource.COUNTED_AGAIN.value}
)
_INT32_MIN = -2_147_483_648
_INT32_MAX = 2_147_483_647
_MAX_EVENT_TIMESTAMP = 4_102_444_800.0  # Year 2100.

_metadata = MetaData()

_projects = Table(
    "projects",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("short_name", Text),
    Column("state", Text),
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

_links = Table(
    "links",
    _metadata,
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("from_kind", Text),
    Column("from_id", Text),
    Column("to_kind", Text),
    Column("to_id", Text),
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


@dataclass(frozen=True, slots=True)
class IngestContext:
    """Scope and actor for one ingest call."""

    organization_id: str
    allowed_project_id: str | None
    now: datetime
    created_by: str
    # How many events each run has. Kept here, so that a file read line by line counts a run once.
    event_counts: dict[str, int] = field(default_factory=dict)


def validate_event_dict(event: object) -> str | None:
    """Return a plain error message if an event dict is malformed, else None."""
    if not isinstance(event, dict):
        return "Event must be a JSON object."
    run_id = event.get("run_id")
    if not isinstance(run_id, str) or not run_id.strip():
        return "Event needs a non-empty string run_id."
    number = event.get("number")
    if isinstance(number, bool) or not isinstance(number, int) or number < 0:
        return "Event needs a non-negative integer number."
    kind = event.get("kind")
    if not isinstance(kind, str) or not kind.strip():
        return "Event needs a non-empty string kind."
    return _validate_event_fields(event, kind)


def _validate_event_fields(event: dict[str, Any], kind: str) -> str | None:  # noqa: C901, PLR0911
    if (
        "settings" in event
        and event["settings"] is not None
        and not isinstance(event["settings"], dict)
    ):
        return "Event settings must be a JSON object."
    if (
        "environment" in event
        and event["environment"] is not None
        and not isinstance(event["environment"], dict)
    ):
        return "Event environment must be a JSON object."
    if (
        "changed_files" in event
        and event["changed_files"] is not None
        and not isinstance(event["changed_files"], list)
    ):
        return "Event changed_files must be a list."
    if "step" in event and event["step"] is not None:
        step = event["step"]
        if (
            isinstance(step, bool)
            or not isinstance(step, int)
            or not (_INT32_MIN <= step <= _INT32_MAX)
        ):
            return "Event step must fit in a 32-bit integer."
    if kind == "metric" and "value" in event:
        val = event["value"]
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not isfinite(float(val)):
            return "Metric value must be a finite number."
    if kind == "file" and "size" in event:
        size = event["size"]
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            return "File size must be a non-negative integer."
    if kind == "predictions" and "rows" in event and not isinstance(event["rows"], list):
        return "Predictions rows must be a list."
    return None


def parse_otlp_events(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:  # noqa: C901
    """Extract event dicts and parse errors from an OTLP ExportLogsServiceRequest body."""
    events: list[dict[str, Any]] = []
    errors: list[str] = []
    resource_logs = payload.get("resourceLogs", [])
    if not isinstance(resource_logs, list):
        return [], ["resourceLogs must be a list."]
    for resource_log in resource_logs:
        if not isinstance(resource_log, dict):
            errors.append("resourceLogs entries must be JSON objects.")
            continue
        scope_logs = resource_log.get("scopeLogs", [])
        if not isinstance(scope_logs, list):
            errors.append("scopeLogs must be a list.")
            continue
        for scope_log in scope_logs:
            if not isinstance(scope_log, dict):
                errors.append("scopeLogs entries must be JSON objects.")
                continue
            log_records = scope_log.get("logRecords", [])
            if not isinstance(log_records, list):
                errors.append("logRecords must be a list.")
                continue
            for record in log_records:
                if not isinstance(record, dict):
                    errors.append("logRecords entries must be JSON objects.")
                    continue
                event, err = _record_to_event(record)
                if err is not None:
                    errors.append(err)
                elif event is not None:
                    events.append(event)
    return events, errors


def _record_to_event(record: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:  # noqa: C901
    event: dict[str, Any] = {}
    body = record.get("body")
    if isinstance(body, dict) and isinstance(body.get("stringValue"), str):
        try:
            parsed = json.loads(body["stringValue"])
            if isinstance(parsed, dict):
                event.update(parsed)
        except (ValueError, RecursionError):
            return None, "Log record body is not valid JSON."
    attributes = record.get("attributes", [])
    if isinstance(attributes, list):
        for attr in attributes:
            if not isinstance(attr, dict):
                continue
            key = attr.get("key")
            value = attr.get("value")
            if isinstance(key, str) and isinstance(value, dict) and key not in event:
                decoded, err = _decode_otlp_value(value)
                if err is not None:
                    return None, f"Attribute {key!r}: {err}"
                event[key] = decoded
    if not event:
        return None, "Log record is empty."
    validation_error = validate_event_dict(event)
    if validation_error is not None:
        return None, validation_error
    return event, None


def _decode_otlp_value(value: dict[str, Any]) -> tuple[str | int | float | bool | None, str | None]:  # noqa: PLR0911
    if "stringValue" in value:
        return str(value["stringValue"]), None
    if "intValue" in value:
        try:
            return int(value["intValue"]), None
        except (TypeError, ValueError):
            return None, "intValue must be an integer."
    if "doubleValue" in value:
        try:
            num = float(value["doubleValue"])
        except (TypeError, ValueError):
            return None, "doubleValue must be a number."
        if not isfinite(num):
            return None, "doubleValue must be finite."
        return num, None
    if "boolValue" in value:
        return bool(value["boolValue"]), None
    return None, None


def _project_is_active(connection: Connection, organization_id: str, project_id: str) -> bool:
    state = connection.scalar(
        select(_projects.c.state)
        .where(_projects.c.organization_id == organization_id)
        .where(_projects.c.id == project_id)
    )
    return bool(state == "active")


def _find_experiment_for_ticket(
    connection: Connection, organization_id: str, project_id: str, ticket_id: str
) -> str | None:
    """Find an experiment linked to this ticket (in either direction)."""
    row = connection.execute(
        select(_links.c.from_kind, _links.c.from_id, _links.c.to_kind, _links.c.to_id)
        .where(_links.c.organization_id == organization_id)
        .where(_links.c.project_id == project_id)
        .where(
            or_(
                and_(
                    _links.c.from_kind == "ticket",
                    _links.c.from_id == ticket_id,
                    _links.c.to_kind == "experiment",
                ),
                and_(
                    _links.c.from_kind == "experiment",
                    _links.c.to_kind == "ticket",
                    _links.c.to_id == ticket_id,
                ),
            )
        )
        .limit(1)
    ).first()
    if row is None:
        return None
    if row.from_kind == "experiment":
        return str(row.from_id)
    return str(row.to_id)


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
        experiment_id = _find_experiment_for_ticket(connection, organization_id, proj_id, ticket_id)
        return proj_id, ticket_id, experiment_id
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
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = float(raw)
        if isfinite(val) and 0 < val < _MAX_EVENT_TIMESTAMP:
            try:
                return datetime.fromtimestamp(val, tz=UTC)
            except (OverflowError, OSError, ValueError):
                return fallback
    return fallback


def _time_of_event(event: dict[str, Any], now: datetime) -> datetime:
    """When the script says it happened, but never in the future.

    A run sent later from a file keeps its own times. The last signal is always the server's time,
    so a wrong clock cannot hide that a run went silent.
    """
    return min(_event_time(event, now), now)


def _ensure_run_exists(  # noqa: PLR0911
    connection: Connection,
    store: RunStore,
    event: dict[str, Any],
    context: IngestContext,
) -> tuple[str | None, str | None]:
    """Return (project_id, error_or_None) after ensuring the run row exists."""
    run_id = str(event["run_id"])
    existing = store.find_run_row(run_id)
    if existing is not None:
        proj_id = str(existing.project_id)
        if context.allowed_project_id is not None and proj_id != context.allowed_project_id:
            return None, "forbidden"
        if not _project_is_active(connection, context.organization_id, proj_id):
            return None, "archived"
        return proj_id, None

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
    if not _project_is_active(connection, context.organization_id, project_id):
        return None, "archived"

    store.add_run(
        {
            "id": run_id,
            "project_id": project_id,
            "number": store.next_number(project_id),
            "state": "running",
            "ticket_id": ticket_id,
            "experiment_id": experiment_id,
            "commit": event.get("commit") if isinstance(event.get("commit"), str) else None,
            "has_uncommitted_changes": bool(event.get("has_uncommitted_changes", False)),
            "changed_files": list(event.get("changed_files") or []),
            "seed": event.get("seed")
            if isinstance(event.get("seed"), int) and not isinstance(event.get("seed"), bool)
            else None,
            "settings": dict(event.get("settings") or {}),
            "environment": dict(event.get("environment") or {}),
            "computer": event.get("computer") if isinstance(event.get("computer"), str) else None,
            "sent_by": NumberSource.SENT_BY_SCRIPT.value,
            "started_at": _time_of_event(event, context.now),
            "ended_at": None,
            "last_signal_at": context.now,
            "created_by": context.created_by,
            "created_at": context.now,
        }
    )
    _link_to_task(connection, context.organization_id, project_id, event)
    return project_id, None


def _link_to_task(
    connection: Connection, organization_id: str, project_id: str, event: dict[str, Any]
) -> None:
    """List the run under the agent's task that the script names, if it names one."""
    task_id = event.get("task_id")
    if isinstance(task_id, str) and task_id:
        link_run_to_task(connection, organization_id, project_id, task_id, str(event["run_id"]))


def _apply_event_side_effects(
    connection: Connection,
    store: RunStore,
    project_id: str,
    event: dict[str, Any],
    context: IngestContext,
) -> None:
    run_id = str(event["run_id"])
    at = _time_of_event(event, context.now)
    kind = str(event["kind"])
    if kind == "finish":
        store.update_run_signal(run_id, last_signal_at=context.now, state="finished", ended_at=at)
        return
    if kind == "fail":
        store.update_run_signal(run_id, last_signal_at=context.now, state="failed", ended_at=at)
        return
    store.update_run_signal(run_id, last_signal_at=context.now)
    scope = RecountScope(
        organization_id=context.organization_id,
        project_id=project_id,
        run_id=run_id,
    )
    if kind == "result" and event.get("name") is not None and "value" in event:
        name = _record_result_event(store, project_id, run_id, event, at)
        if name is not None:
            maybe_recount_after_result(connection, scope, name, at)
    elif kind == "predictions":
        record_predictions_and_recount(connection, scope, event, at)
    elif kind == "file" and event.get("name") and event.get("sha256"):
        size = int(event.get("size", 0))
        if size >= 0:
            store.add_file(
                {
                    "id": str(uuid4()),
                    "project_id": project_id,
                    "run_id": run_id,
                    "name": str(event["name"]),
                    "size": size,
                    "sha256": str(event["sha256"]),
                    "place": str(event.get("place", "")),
                    "created_at": at,
                }
            )


def _record_result_event(
    store: RunStore, project_id: str, run_id: str, event: dict[str, Any], at: datetime
) -> str | None:
    name = str(event["name"]).strip()
    if not name:
        return None
    raw_value = event["value"]
    if isinstance(raw_value, float) and not isfinite(raw_value):
        return None
    value_text = str(raw_value)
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
                "unit": event.get("unit") if isinstance(event.get("unit"), str) else None,
                "source": NumberSource.SENT_BY_SCRIPT.value,
                "correct_count": event.get("correct_count")
                if isinstance(event.get("correct_count"), int)
                else None,
                "total_count": event.get("total_count")
                if isinstance(event.get("total_count"), int)
                else None,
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
        return name
    # Never let a late script value overwrite a person's correction or counted_again score.
    if existing.source in _PROTECTED_SOURCES:
        return None
    if existing.value != value_text:
        store.add_result_version(
            result_id=str(existing.id),
            version_id=str(uuid4()),
            value=value_text,
            source=NumberSource.SENT_BY_SCRIPT.value,
            reason="Updated by script",
            at=at,
        )
    return name


def ingest_events(  # noqa: C901, PLR0915
    connection: Connection, context: IngestContext, events: Sequence[dict[str, Any]]
) -> IngestSummary:
    """Ingest normalized run events idempotently using (run_id, number) uniqueness."""
    organization_id = context.organization_id
    now = context.now
    store = RunStore(connection, organization_id)
    accepted = 0
    duplicates = 0
    errors: list[str] = []
    event_counts = context.event_counts

    for event in events:
        validation_error = validate_event_dict(event)
        if validation_error is not None:
            errors.append(validation_error)
            continue

        run_id = str(event["run_id"])
        number = int(event["number"])
        kind = str(event["kind"])
        at = _event_time(event, now)

        project_id, err = _ensure_run_exists(connection, store, event, context)
        if err == "forbidden":
            return IngestSummary(
                accepted=accepted,
                duplicates=duplicates,
                errors=("This script key cannot send runs to another project.",),
                status_code=403,
            )
        if err == "archived":
            return IngestSummary(
                accepted=accepted,
                duplicates=duplicates,
                errors=("This project is archived or deleted and cannot receive new runs.",),
                status_code=409,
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
        numeric_value = (
            float(raw_val)
            if isinstance(raw_val, (int, float))
            and not isinstance(raw_val, bool)
            and isfinite(float(raw_val))
            else None
        )
        inserted = store.insert_event_if_new(
            {
                "id": str(uuid4()),
                "project_id": project_id,
                "run_id": run_id,
                "number": number,
                "kind": kind,
                "name": str(event["name"]) if event.get("name") is not None else None,
                "step": int(event["step"])
                if isinstance(event.get("step"), int) and not isinstance(event.get("step"), bool)
                else None,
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
    except (ValueError, RecursionError):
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
        events, parse_errors = parse_otlp_events(payload)
        if parse_errors and not events:
            return error_answer(422, " ".join(parse_errors))
        context = IngestContext(organization_id, allowed_project_id, now, created_by)
        summary = ingest_events(connection, context, events)
    all_errors = list(parse_errors) + list(summary.errors)
    if summary.status_code != 200:  # noqa: PLR2004
        return error_answer(summary.status_code, " ".join(all_errors))
    return JSONResponse(
        {
            "accepted": summary.accepted,
            "duplicates": summary.duplicates,
            "errors": all_errors,
        },
        status_code=200,
    )
