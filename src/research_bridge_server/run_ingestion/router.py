"""The web address that scripts send their run events to."""

import json
from ipaddress import ip_address
from typing import Any

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Connection

from research_bridge_server.core.clock import current_time
from research_bridge_server.core.http.request_rules import RECEIVING_PATH
from research_bridge_server.database.engine import transaction
from research_bridge_server.run_ingestion.exceptions import (
    RequestUnreadable,
    SenderUnknown,
    TooManyRequests,
)
from research_bridge_server.run_ingestion.otlp import parse_otlp_events
from research_bridge_server.run_ingestion.service import RunIngestion, RunSource
from research_bridge_server.script_keys.models import KeyRateLimiter, extract_bearer_token
from research_bridge_server.script_keys.service import verify_script_key

router = APIRouter(tags=["run-receive"])

_rate_limiter = KeyRateLimiter()
_ON_THIS_COMPUTER = "__local__"


@router.post(RECEIVING_PATH)
async def receive_otlp_logs(request: Request) -> dict[str, Any]:
    """Receive run events encoded as OTLP/HTTP JSON."""
    # In a thread: saving a large batch must not stop every other request.
    return await run_in_threadpool(_receive, request, await request.body())


def _receive(request: Request, body: bytes) -> dict[str, Any]:
    now = current_time(request)
    with transaction(request.app.state.engine) as connection:
        # First of all: a stranger must not make the server read a large body.
        source = _find_sender(request, connection)
        events, unreadable = parse_otlp_events(_decode(body))
        if unreadable and not events:
            raise RequestUnreadable(" ".join(unreadable))
        summary = RunIngestion(connection, source, now).save(enumerate(events))
    return {
        "accepted": summary.accepted,
        "duplicates": summary.duplicates,
        "errors": [*unreadable, *(message for _, message in summary.errors)],
    }


def _find_sender(request: Request, connection: Connection) -> RunSource:
    """Return who sends this. Raises SenderUnknown or TooManyRequests."""
    now = current_time(request)
    listeners = request.app.state.run_listeners
    client_ip = request.client.host if request.client is not None else None
    secret = extract_bearer_token(request.headers.get("authorization"))
    if secret is not None:
        key = verify_script_key(connection, secret, now=now, from_ip=client_ip)
        if key is None:
            raise SenderUnknown("The script key was refused. Create a new key and try again.")
        _require_calm(key.id)
        return RunSource(key.organization_id, key.project_id, f"script-key:{key.id}", listeners)

    accounts = request.app.state.accounts
    if accounts.mode == "personal" and _is_this_computer(client_ip):
        person = accounts.identify(request, connection, now)
        if person is not None:
            _require_calm(_ON_THIS_COMPUTER)
            return RunSource(person.organization_id, None, person.id, listeners)
    raise SenderUnknown("Include Authorization: Bearer <script-key> to send runs.")


def _require_calm(sender: str) -> None:
    if not _rate_limiter.allow(sender):
        raise TooManyRequests(
            "Too many requests for this key (limit is 600 per minute). Retry shortly."
        )


def _is_this_computer(client_ip: str | None) -> bool:
    try:
        return client_ip is not None and ip_address(client_ip).is_loopback
    except ValueError:
        return False


def _decode(body: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError) as error:
        raise RequestUnreadable("Request body must be valid JSON.") from error
    if not isinstance(payload, dict):
        raise RequestUnreadable("Request body must be a JSON object.")
    return payload
