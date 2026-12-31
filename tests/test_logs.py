"""Log lines of a shared server can be read by a program."""

import json
import logging

from research_bridge_server.core.log_config import JsonFormatter


def _format(message: str, **extra: object) -> dict[str, object]:
    logger = logging.getLogger("test")
    record = logger.makeRecord("test", logging.INFO, "f", 1, message, (), None, extra=extra)
    line = JsonFormatter().format(record)
    assert "\n" not in line
    found: dict[str, object] = json.loads(line)
    return found


def test_a_shared_server_writes_one_json_object_on_each_line():
    line = _format("signed in", person_id="p1", note='text "with"\nERROR a false line')
    assert line["message"] == "signed in"
    assert line["person_id"] == "p1"
    assert line["note"] == 'text "with"\nERROR a false line'
    assert {"time", "level", "logger", "request_id"} <= line.keys()


def test_extra_text_cannot_replace_the_request_id_or_level():
    line = _format("signed in", level="FALSE", time="FALSE")
    assert line["level"] == "INFO"
    assert line["time"] != "FALSE"
