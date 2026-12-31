"""Reads the lines of .jsonl and .csv files, and notes the lines that cannot be read."""

import csv
import io
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from research_bridge_server.run_ingestion.event_rules import find_problem
from research_bridge_server.run_ingestion.exceptions import FileUnusable

_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")

type Line = tuple[int, dict[str, Any]]


@dataclass(slots=True)
class FileContent:
    """The readable lines of a file with their numbers, and what is wrong with the others."""

    columns: list[str] = field(default_factory=list)
    lines: list[Line] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)

    def refuse(self, line: int, message: str) -> None:
        """Note a line that is left out."""
        self.errors.append({"line": line, "message": message})


def read_events(data: bytes) -> FileContent:
    """Read one run event from each line. Raises FileUnusable."""
    content = FileContent()
    for number, item in _json_lines(data, content):
        problem = find_problem(item)
        if problem is None:
            content.lines.append((number, item))
        else:
            content.refuse(number, problem)
    return content


def read_json_table(data: bytes) -> FileContent:
    """Read one row from each line. The columns are the names of all rows, in order."""
    content = FileContent()
    columns: dict[str, None] = {}  # Keeps the order, and finds a name at once.
    for number, item in _json_lines(data, content):
        if isinstance(item, dict):
            columns.update(dict.fromkeys(item))
            content.lines.append((number, item))
        else:
            content.refuse(number, "Line must be a JSON object.")
    content.columns = list(columns)
    return content


def read_csv_table(data: bytes) -> FileContent:
    """Read one row from each line after the header. Raises FileUnusable."""
    text = _decode(data)
    content = FileContent()
    if "\x00" in text:
        for number, line in enumerate(text.splitlines(), start=1):
            if "\x00" in line:
                content.refuse(number, "Line contains a NUL byte.")
        return content
    try:
        reader = csv.DictReader(io.StringIO(text))
        content.columns = list(reader.fieldnames or [])
        for number, row in enumerate(reader, start=2):
            if None in row:
                content.refuse(number, "Row has more columns than header.")
            else:
                content.lines.append((number, dict(row)))
    except csv.Error as error:
        raise FileUnusable(f"CSV file could not be read: {error}") from error
    return content


def _json_lines(data: bytes, content: FileContent) -> Iterator[tuple[int, Any]]:
    for number, line in enumerate(_decode(data).splitlines(), start=1):
        if not line.strip():
            continue
        if "\x00" in line:
            content.refuse(number, "Line contains a NUL byte.")
            continue
        try:
            item = json.loads(line)
        except (ValueError, RecursionError):
            content.refuse(number, "Line is not valid JSON.")
            continue
        yield number, item


def _decode(data: bytes) -> str:
    if data.startswith(_UTF16_BOMS):
        raise FileUnusable("File appears to be UTF-16. Save it as UTF-8 and try again.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise FileUnusable(
            "File is not valid UTF-8 text. Save it as UTF-8 and try again."
        ) from error
