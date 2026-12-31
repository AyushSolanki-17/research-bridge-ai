"""Registry of functions that resolve record titles, states and projects for links."""

from collections.abc import Callable, Sequence

from sqlalchemy import Connection

from research_bridge_server.traceability.models import RecordKind, RecordSummary

RecordResolver = Callable[
    [Connection, str, Sequence[str]],
    dict[str, RecordSummary],
]

_RESOLVERS: dict[RecordKind, RecordResolver] = {}


def register_kind(kind: RecordKind, resolver: RecordResolver) -> None:
    """Register the function that returns titles and states for one record kind."""
    _RESOLVERS[kind] = resolver


def is_kind_registered(kind: RecordKind) -> bool:
    """Return True if a resolver has been registered for this kind."""
    return kind in _RESOLVERS


def resolve_records(
    connection: Connection,
    organization_id: str,
    kind: RecordKind,
    record_ids: Sequence[str],
) -> dict[str, RecordSummary]:
    """Resolve record summaries for the given IDs of one kind."""
    if not record_ids:
        return {}
    resolver = _RESOLVERS.get(kind)
    if resolver is None:
        return {}
    return resolver(connection, organization_id, record_ids)
