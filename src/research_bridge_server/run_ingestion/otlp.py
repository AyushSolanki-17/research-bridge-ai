"""Reads run events from an OTLP/HTTP JSON request."""

import json
from collections.abc import Iterator
from math import isfinite
from typing import Any

from research_bridge_server.run_ingestion.event_rules import Event, find_problem

type _Decoded = str | int | float | bool | None


def parse_otlp_events(payload: dict[str, Any]) -> tuple[list[Event], list[str]]:
    """Return the usable events, and what is wrong with the others."""
    events: list[Event] = []
    errors: list[str] = []
    for resource_log in _entries(payload, "resourceLogs", errors):
        for scope_log in _entries(resource_log, "scopeLogs", errors):
            for record in _entries(scope_log, "logRecords", errors):
                try:
                    event = _to_event(record)
                except ValueError as error:
                    errors.append(str(error))
                    continue
                problem = find_problem(event)
                if problem is None:
                    events.append(event)
                else:
                    errors.append(problem)
    return events, errors


def _entries(parent: dict[str, Any], name: str, errors: list[str]) -> Iterator[dict[str, Any]]:
    """Yield the objects of a list, and note everything that is not one."""
    found = parent.get(name, [])
    if not isinstance(found, list):
        errors.append(f"{name} must be a list.")
        return
    for entry in found:
        if isinstance(entry, dict):
            yield entry
        else:
            errors.append(f"{name} entries must be JSON objects.")


def _to_event(record: dict[str, Any]) -> Event:
    """Join the record's JSON body with its attributes. Raises ValueError in plain words."""
    event = _read_body(record.get("body"))
    attributes = record.get("attributes", [])
    for attribute in attributes if isinstance(attributes, list) else []:
        if not isinstance(attribute, dict):
            continue
        key, value = attribute.get("key"), attribute.get("value")
        if isinstance(key, str) and isinstance(value, dict) and key not in event:
            try:
                event[key] = _decode_value(value)
            except ValueError as error:
                raise ValueError(f"Attribute {key!r}: {error}") from error
    if not event:
        raise ValueError("Log record is empty.")
    return event


def _read_body(body: object) -> Event:
    text = body.get("stringValue") if isinstance(body, dict) else None
    if not isinstance(text, str):
        return {}
    try:
        parsed = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise ValueError("Log record body is not valid JSON.") from error
    return parsed if isinstance(parsed, dict) else {}


def _decode_value(value: dict[str, Any]) -> _Decoded:
    if "stringValue" in value:
        return str(value["stringValue"])
    if "intValue" in value:
        try:
            return int(value["intValue"])
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("intValue must be an integer.") from error
    if "doubleValue" in value:
        return _decode_double(value["doubleValue"])
    return bool(value["boolValue"]) if "boolValue" in value else None


def _decode_double(value: object) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("doubleValue must be a number.") from error
    if not isfinite(number):
        raise ValueError("doubleValue must be finite.")
    return number
