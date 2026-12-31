"""Recount run scores from sent predictions and deduplicate repeated documents."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Table,
    Text,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.runs.models import NumberSource
from research_bridge_server.runs.store import RunStore

_metadata = MetaData()

_answers = Table(
    "run_answer",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("run_id", Text),
    Column("document_id", Text),
    Column("sequence", Integer),
    Column("predicted", Text),
    Column("expected", Text),
    Column("is_right", Boolean),
    Column("is_repeated", Boolean),
    Column("is_missing", Boolean),
    Column("created_at", DateTime(timezone=True)),
)

_runs = Table(
    "run",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("recount", JSONB),
)

SUPPORTED_METRICS = frozenset({"accuracy", "macro_f1", "exact_match", "mae", "mean_absolute_error"})
PERCENT_THRESHOLD = 1.0
PERCENT_TOLERANCE = 0.05
UNIT_TOLERANCE = 0.001


@dataclass(frozen=True, slots=True)
class AnswerItem:
    """One answer row stored for a document in a run."""

    id: str
    document_id: str
    sequence: int
    predicted: str | None
    expected: str | None
    is_right: bool | None
    is_repeated: bool
    is_missing: bool


@dataclass(frozen=True, slots=True)
class DeduplicatedAnswers:
    """Final answer per document plus repeated and missing rows."""

    unique_rows: tuple[AnswerItem, ...]
    repeated_ids: frozenset[str]
    missing_count: int
    total_answers: int


def deduplicate_answers(rows: Sequence[AnswerItem]) -> DeduplicatedAnswers:
    """Keep the last answer for each document and mark earlier ones as repeated."""
    present = [row for row in rows if not row.is_missing]
    missing_count = sum(1 for row in rows if row.is_missing)

    by_doc: dict[str, list[AnswerItem]] = defaultdict(list)
    for row in sorted(present, key=lambda item: item.sequence):
        by_doc[row.document_id].append(row)

    unique: list[AnswerItem] = []
    repeated_ids: set[str] = set()
    for doc_rows in by_doc.values():
        for earlier in doc_rows[:-1]:
            repeated_ids.add(earlier.id)
        unique.append(doc_rows[-1])
    return DeduplicatedAnswers(
        unique_rows=tuple(unique),
        repeated_ids=frozenset(repeated_ids),
        missing_count=missing_count,
        total_answers=len(present),
    )


def compute_score(
    metric_name: str,
    unique_rows: Sequence[AnswerItem],
    *,
    as_percent: bool = False,
) -> tuple[float | None, str | None]:
    """Compute a supported score from unique answers, or explain why it cannot be counted."""
    metric = metric_name.strip().lower()
    if metric not in SUPPORTED_METRICS:
        return None, "Cannot be counted here."
    if not unique_rows:
        return None, "No answers to count."

    if metric == "accuracy":
        score = _accuracy(unique_rows)
    elif metric == "exact_match":
        score = _exact_match(unique_rows)
    elif metric == "macro_f1":
        score = _macro_f1(unique_rows)
    else:
        score = _mean_absolute_error(unique_rows)

    if score is None:
        return None, "Cannot be counted here."
    if as_percent and metric in ("accuracy", "exact_match", "macro_f1"):
        return round(score * 100.0, 4), None
    return round(score, 6), None


def _accuracy(rows: Sequence[AnswerItem]) -> float | None:
    right = 0
    counted = 0
    for row in rows:
        if row.is_right is not None:
            right += 1 if row.is_right else 0
            counted += 1
        elif row.predicted is not None and row.expected is not None:
            right += 1 if row.predicted == row.expected else 0
            counted += 1
    return (right / counted) if counted else None


def _exact_match(rows: Sequence[AnswerItem]) -> float | None:
    right = 0
    counted = 0
    for row in rows:
        if row.predicted is not None and row.expected is not None:
            right += 1 if row.predicted.strip() == row.expected.strip() else 0
            counted += 1
        elif row.is_right is not None:
            right += 1 if row.is_right else 0
            counted += 1
    return (right / counted) if counted else None


def _macro_f1(rows: Sequence[AnswerItem]) -> float | None:
    pairs = [
        (row.predicted, row.expected)
        for row in rows
        if row.predicted is not None and row.expected is not None
    ]
    if not pairs:
        return None
    labels = sorted({pred for pred, _ in pairs} | {exp for _, exp in pairs})
    f1_sum = 0.0
    for label in labels:
        tp = sum(1 for pred, exp in pairs if pred == label and exp == label)
        fp = sum(1 for pred, exp in pairs if pred == label and exp != label)
        fn = sum(1 for pred, exp in pairs if pred != label and exp == label)
        denom = 2 * tp + fp + fn
        f1_sum += (2 * tp / denom) if denom else 0.0
    return f1_sum / len(labels) if labels else None


def _mean_absolute_error(rows: Sequence[AnswerItem]) -> float | None:
    errors: list[float] = []
    for row in rows:
        if row.predicted is None or row.expected is None:
            continue
        try:
            errors.append(abs(float(row.predicted) - float(row.expected)))
        except ValueError:
            return None
    return (sum(errors) / len(errors)) if errors else None


def _format_recount_value(value: float, sent: float | None, as_percent: bool) -> str:
    if as_percent:
        decimals = 1 if sent is not None and round(sent, 1) == sent else 2
        return f"{round(value, decimals)}"
    return f"{round(value, 4)}"


def _differs_beyond_rounding(sent: float, counted: float, as_percent: bool) -> bool:
    tolerance = PERCENT_TOLERANCE if as_percent else UNIT_TOLERANCE
    return abs(sent - counted) > tolerance


def record_predictions_and_recount(
    connection: Connection,
    organization_id: str,
    project_id: str,
    run_id: str,
    event: dict[str, Any],
    at: datetime,
) -> dict[str, Any]:
    """Store prediction answers privately and recount the run's score."""
    rows = event.get("rows") or []
    only_rw = bool(event.get("only_right_or_wrong", False))
    current_max = int(
        connection.scalar(
            select(func.coalesce(func.max(_answers.c.sequence), 0))
            .where(_answers.c.organization_id == organization_id)
            .where(_answers.c.run_id == run_id)
        )
        or 0
    )

    to_insert: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or "document_id" not in row:
            continue
        current_max += 1
        is_missing = bool(row.get("missing", False))
        predicted = None if (only_rw or is_missing) else _as_text(row.get("predicted"))
        expected = None if (only_rw or is_missing) else _as_text(row.get("expected"))
        raw_right = row.get("right")
        is_right = (
            bool(raw_right)
            if isinstance(raw_right, bool)
            else (predicted == expected if predicted is not None and expected is not None else None)
        )
        to_insert.append(
            {
                "id": str(uuid4()),
                "organization_id": organization_id,
                "project_id": project_id,
                "run_id": run_id,
                "document_id": str(row["document_id"]),
                "sequence": current_max,
                "predicted": predicted,
                "expected": expected,
                "is_right": None if is_missing else is_right,
                "is_repeated": False,
                "is_missing": is_missing,
                "created_at": at,
            }
        )
    if to_insert:
        connection.execute(insert(_answers), to_insert)

    return recount_run_answers(
        connection,
        RecountScope(
            organization_id=organization_id,
            project_id=project_id,
            run_id=run_id,
        ),
        metric_name=str(event.get("metric") or "accuracy"),
        sent_score=_as_float(event.get("sent_score")),
        at=at,
    )


@dataclass(frozen=True, slots=True)
class RecountScope:
    """Organization, project, and run being recounted."""

    organization_id: str
    project_id: str
    run_id: str


def recount_run_answers(
    connection: Connection,
    scope: RecountScope,
    *,
    metric_name: str,
    sent_score: float | None,
    at: datetime,
) -> dict[str, Any]:
    """Deduplicate stored answers, recount score, and save a new version if changed."""
    organization_id = scope.organization_id
    project_id = scope.project_id
    run_id = scope.run_id
    db_rows = connection.execute(
        select(_answers)
        .where(_answers.c.organization_id == organization_id)
        .where(_answers.c.run_id == run_id)
        .order_by(_answers.c.sequence.asc())
    ).all()
    items = [
        AnswerItem(
            id=row.id,
            document_id=row.document_id,
            sequence=int(row.sequence),
            predicted=row.predicted,
            expected=row.expected,
            is_right=row.is_right,
            is_repeated=bool(row.is_repeated),
            is_missing=bool(row.is_missing),
        )
        for row in db_rows
    ]
    dedup = deduplicate_answers(items)
    if dedup.repeated_ids:
        connection.execute(
            update(_answers)
            .where(_answers.c.organization_id == organization_id)
            .where(_answers.c.run_id == run_id)
            .where(_answers.c.id.in_(list(dedup.repeated_ids)))
            .values(is_repeated=True)
        )

    store = RunStore(connection, organization_id)
    existing_result = store.find_result_row(run_id, metric_name, lock=True)
    effective_sent = sent_score
    if effective_sent is None and existing_result is not None:
        effective_sent = _as_float(existing_result.value)

    as_percent = effective_sent is not None and effective_sent > PERCENT_THRESHOLD
    counted, message = compute_score(metric_name, dedup.unique_rows, as_percent=as_percent)

    recount_summary: dict[str, Any] = {
        "name": metric_name,
        "sent": effective_sent,
        "counted": counted,
        "answers": dedup.total_answers,
        "documents": len(dedup.unique_rows),
        "repeated": len(dedup.repeated_ids),
        "missing": dedup.missing_count,
    }
    if message is not None:
        recount_summary["message"] = message

    connection.execute(
        update(_runs)
        .where(_runs.c.organization_id == organization_id)
        .where(_runs.c.id == run_id)
        .values(recount=recount_summary)
    )

    if (
        counted is not None
        and effective_sent is not None
        and _differs_beyond_rounding(effective_sent, counted, as_percent)
    ):
        formatted = _format_recount_value(counted, effective_sent, as_percent)
        reason = (
            f"Counted again from {len(dedup.unique_rows)} unique documents "
            f"({len(dedup.repeated_ids)} repeated removed): "
            f"{effective_sent} became {formatted}."
        )
        if existing_result is not None:
            store.add_result_version(
                result_id=str(existing_result.id),
                version_id=str(uuid4()),
                value=formatted,
                source=NumberSource.COUNTED_AGAIN.value,
                reason=reason,
                at=at,
            )
        else:
            result_id = str(uuid4())
            store.add_result_with_version(
                {
                    "id": result_id,
                    "project_id": project_id,
                    "run_id": run_id,
                    "name": metric_name,
                    "value": formatted,
                    "unit": "%" if as_percent else None,
                    "source": NumberSource.COUNTED_AGAIN.value,
                    "correct_count": None,
                    "total_count": None,
                    "updated_at": at,
                },
                {
                    "id": str(uuid4()),
                    "result_id": result_id,
                    "version_number": 1,
                    "value": formatted,
                    "source": NumberSource.COUNTED_AGAIN.value,
                    "reason": reason,
                    "at": at,
                },
            )

    return recount_summary


def list_run_answers(
    connection: Connection,
    organization_id: str,
    run_id: str,
    *,
    only: str | None = None,
) -> list[dict[str, Any]]:
    """List answers for a run, optionally filtered to repeated, wrong, or missing."""
    query = (
        select(_answers)
        .where(_answers.c.organization_id == organization_id)
        .where(_answers.c.run_id == run_id)
    )
    if only == "repeated":
        query = query.where(_answers.c.is_repeated.is_(True))
    elif only == "wrong":
        query = query.where(_answers.c.is_right.is_(False)).where(_answers.c.is_repeated.is_(False))
    elif only == "missing":
        query = query.where(_answers.c.is_missing.is_(True))
    rows = connection.execute(query.order_by(_answers.c.sequence.asc())).all()
    return [
        {
            "id": row.id,
            "document_id": row.document_id,
            "sequence": int(row.sequence),
            "predicted": row.predicted,
            "expected": row.expected,
            "is_right": row.is_right,
            "is_repeated": bool(row.is_repeated),
            "is_missing": bool(row.is_missing),
        }
        for row in rows
    ]


def delete_run_answers(connection: Connection, organization_id: str, run_id: str) -> int:
    """Delete private answer rows while keeping the run's score and recount summary."""
    result = connection.execute(
        delete(_answers)
        .where(_answers.c.organization_id == organization_id)
        .where(_answers.c.run_id == run_id)
    )
    return int(result.rowcount or 0)


def _as_text(value: object) -> str | None:
    return str(value) if value is not None else None


def _as_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value))
    except ValueError:
        return None
