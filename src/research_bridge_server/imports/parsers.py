"""Parsers for Markdown ticket tables and CSV backlog files."""

import csv
import hashlib
import io
import re
from collections.abc import Iterator

from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.imports.models import NO_CHECKS_IN_FILE, ImportProblem, ImportRow

_TITLE_KEYS = ("title", "ticket", "name")
_ID_KEYS = ("id", "key", "number")
_MAX_TITLE_LENGTH = 200
_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")


def parse_markdown_tickets(content: str) -> tuple[list[ImportRow], list[ImportProblem]]:
    """Parse Markdown tables into ImportRows, handling escaped pipes and line-numbered errors."""
    rows: list[ImportRow] = []
    problems: list[ImportProblem] = []
    headers: list[str] | None = None
    for line_no, raw in enumerate(content.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped.startswith("|") or not stripped.endswith("|"):
            headers = None
            continue
        cells = [cell.strip().replace(r"\|", "|") for cell in _UNESCAPED_PIPE.split(stripped[1:-1])]
        if all(set(cell) <= {"-", ":", " "} and cell for cell in cells):
            continue
        if headers is None:
            headers = [cell.lower() for cell in cells]
            continue
        if len(cells) != len(headers):
            problems.append(
                ImportProblem(
                    line=line_no,
                    message=f"Expected {len(headers)} columns, got {len(cells)}.",
                )
            )
            continue
        row, problem = _to_import_row(dict(zip(headers, cells, strict=True)), line_no)
        if problem is not None:
            problems.append(problem)
        elif row is not None:
            rows.append(row)
    return rows, problems


def parse_csv_tickets(content: str) -> tuple[list[ImportRow], list[ImportProblem]]:
    """Parse CSV backlog content into ImportRows, reporting broken rows with line numbers."""
    rows: list[ImportRow] = []
    problems: list[ImportProblem] = []
    reader = csv.reader(io.StringIO(content))
    headers: list[str] | None = None
    for line_no, raw_cells in enumerate(_readable_records(reader), start=1):
        if not any(cell.strip() for cell in raw_cells):
            continue
        if headers is None:
            headers = [cell.strip().lower() for cell in raw_cells]
            continue
        if len(raw_cells) != len(headers):
            problems.append(
                ImportProblem(
                    line=line_no,
                    message=f"Expected {len(headers)} columns, got {len(raw_cells)}.",
                )
            )
            continue
        mapping = {h: c.strip() for h, c in zip(headers, raw_cells, strict=True)}
        row, problem = _to_import_row(mapping, line_no)
        if problem is not None:
            problems.append(problem)
        elif row is not None:
            rows.append(row)
    return rows, problems


def _readable_records(reader: Iterator[list[str]]) -> Iterator[list[str]]:
    line_no = 0
    try:
        for line_no, cells in enumerate(reader, start=1):  # noqa: B007
            yield cells
    except csv.Error as error:
        raise InvalidInputError(f"Line {line_no + 1} cannot be read as CSV: {error}.") from error


def _stable_title_key(title: str) -> str:
    digest = hashlib.sha256(title.strip().lower().encode("utf-8")).hexdigest()[:12]
    return f"title:{digest}"


def _to_import_row(
    mapping: dict[str, str], line_no: int
) -> tuple[ImportRow | None, ImportProblem | None]:
    title = next((mapping[k] for k in _TITLE_KEYS if mapping.get(k)), "")
    if not title:
        return None, ImportProblem(line=line_no, message="Missing ticket title.")
    if len(title) > _MAX_TITLE_LENGTH:
        return None, ImportProblem(
            line=line_no,
            message=f"Title is {len(title)} characters; maximum is {_MAX_TITLE_LENGTH}.",
        )
    source_key = next((mapping[k] for k in _ID_KEYS if mapping.get(k)), "") or _stable_title_key(
        title
    )
    raw_side = mapping.get("side", "engineering").strip().lower()
    side = raw_side if raw_side in {"engineering", "research", "shared"} else "engineering"
    raw_checks = mapping.get("checks", "") or mapping.get("done when", "")
    checks = tuple(c.strip() for c in raw_checks.split(";") if c.strip()) or (NO_CHECKS_IN_FILE,)
    milestone = mapping.get("milestone", "").strip() or None
    return (
        ImportRow(
            source_key=source_key,
            title=title,
            description=mapping.get("description", ""),
            side=side,
            checks=checks,
            milestone=milestone,
            line=line_no,
        ),
        None,
    )
