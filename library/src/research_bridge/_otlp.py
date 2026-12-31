"""Encode run events as OTLP/HTTP JSON log records."""

from __future__ import annotations

import json
from typing import Any


def encode_otlp_logs(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Encode a list of event dicts as an OTLP JSON ExportLogsServiceRequest."""
    log_records: list[dict[str, Any]] = []
    for event in events:
        log_records.append(
            {
                "timeUnixNano": str(int(float(event.get("ts", 0.0)) * 1_000_000_000)),
                "body": {"stringValue": json.dumps(event, separators=(",", ":"))},
                "attributes": _event_attributes(event),
            }
        )
    return {
        "resourceLogs": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "research-bridge"}}
                    ]
                },
                "scopeLogs": [
                    {
                        "scope": {"name": "research_bridge"},
                        "logRecords": log_records,
                    }
                ],
            }
        ]
    }


def _event_attributes(event: dict[str, Any]) -> list[dict[str, Any]]:
    attrs: list[dict[str, Any]] = [
        {"key": "run_id", "value": {"stringValue": str(event.get("run_id", ""))}},
        {"key": "number", "value": {"intValue": str(int(event.get("number", 0)))}},
        {"key": "kind", "value": {"stringValue": str(event.get("kind", ""))}},
    ]
    return attrs
