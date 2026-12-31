"""Recount run scores from sent predictions and deduplicate repeated documents."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Row,
    Table,
    Text,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.runs.errors import RunInvalid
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

_events = Table(
    "run_event",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("run_id", Text),
    Column("kind", Text),
    Column("payload", JSONB),
)

_results = Table(
    "run_result",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("run_id", Text),
    Column("name", Text),
    Column("value", Text),
    Column("source", Text),
)

_result_versions = Table(
    "run_result_version",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("result_id", Text),
    Column("version_number", Integer),
    Column("value", Text),
    Column("source", Text),
)

_runs = Table(
    "run",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("recount", JSONB),
)

SUPPORTED_METRICS = frozenset({"accuracy", "macro_f1", "exact_match", "mae", "mean_absolute_error"})
PERCENT_METRICS = frozenset({"accuracy", "exact_match", "macro_f1"})
ALLOWED_ANSWER_FILTERS = frozenset({"repeated", "wrong", "missing"})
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


@dataclass(frozen=True, slots=True)
class RecountScope:
    """Organization, project, and run being recounted."""

    organization_id: str
    project_id: str
    run_id: str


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
    if as_percent and metric in PERCENT_METRICS:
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
            err = abs(float(row.predicted) - float(row.expected))
        except ValueError:
            return None
        if not isfinite(err):
            return None
        errors.append(err)
    return (sum(errors) / len(errors)) if errors else None


def _format_recount_value(value: float, sent: float | None, as_percent: bool) -> str:
    if as_percent:
        decimals = 1 if sent is not None and round(sent, 1) == sent else 2
        return f"{round(value, decimals)}"
    return f"{round(value, 4)}"


def _differs_beyond_rounding(sent: float, counted: float, as_percent: bool) -> bool:
    tolerance = PERCENT_TOLERANCE if as_percent else UNIT_TOLERANCE
    return abs(sent - counted) > tolerance


def _find_script_sent_value(
    connection: Connection, organization_id: str, result_id: str
) -> float | None:
    """Return the original script-sent value for a result, ignoring counted_again versions."""
    row = connection.execute(
        select(_result_versions.c.value)
        .where(_result_versions.c.organization_id == organization_id)
        .where(_result_versions.c.result_id == result_id)
        .where(_result_versions.c.source != NumberSource.COUNTED_AGAIN.value)
        .order_by(_result_versions.c.version_number.asc())
        .limit(1)
    ).first()
    return _as_float(row.value) if row is not None else None


def _pick_result_name(
    connection: Connection,
    organization_id: str,
    run_id: str,
    explicit_metric: str | None,
) -> str:
    """Use explicit metric if given, else reuse a sole existing result on the run."""
    if explicit_metric and explicit_metric.strip():
        return explicit_metric.strip()
    names = [
        str(row[0])
        for row in connection.execute(
            select(_results.c.name)
            .where(_results.c.organization_id == organization_id)
            .where(_results.c.run_id == run_id)
            .order_by(_results.c.name.asc())
        ).all()
    ]
    if len(names) == 1:
        return names[0]
    return "accuracy"


def record_predictions_and_recount(
    connection: Connection,
    scope: RecountScope,
    event: dict[str, Any],
    at: datetime,
) -> dict[str, Any]:
    """Store prediction answers privately and recount the run's score."""
    raw_rows = event.get("rows")
    rows = raw_rows if isinstance(raw_rows, list) else []
    only_rw = bool(event.get("only_right_or_wrong", False))
    current_max = int(
        connection.scalar(
            select(func.coalesce(func.max(_answers.c.sequence), 0))
            .where(_answers.c.organization_id == scope.organization_id)
            .where(_answers.c.run_id == scope.run_id)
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
                "organization_id": scope.organization_id,
                "project_id": scope.project_id,
                "run_id": scope.run_id,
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

    if event.get("more") is True:  # the script has more answers of this call to send
        return {}

    raw_metric = event.get("metric")
    explicit_metric = (
        str(raw_metric) if isinstance(raw_metric, str) and raw_metric.strip() else None
    )
    metric_name = _pick_result_name(
        connection, scope.organization_id, scope.run_id, explicit_metric
    )
    return recount_run_answers(
        connection,
        scope,
        metric_name=metric_name,
        sent_score=_as_float(event.get("sent_score")),
        at=at,
    )


def maybe_recount_after_result(
    connection: Connection,
    scope: RecountScope,
    result_name: str,
    at: datetime,
) -> None:
    """If answers arrived before the result event, recount now against the script score."""
    answer_count = int(
        connection.scalar(
            select(func.count(_answers.c.id))
            .where(_answers.c.organization_id == scope.organization_id)
            .where(_answers.c.run_id == scope.run_id)
        )
        or 0
    )
    if answer_count == 0:
        return
    previous = connection.scalar(
        select(_runs.c.recount)
        .where(_runs.c.organization_id == scope.organization_id)
        .where(_runs.c.id == scope.run_id)
    )
    is_other_score = isinstance(previous, dict) and previous.get("name") != result_name
    if is_other_score and result_name.lower() not in SUPPORTED_METRICS:
        return
    recount_run_answers(
        connection,
        scope,
        metric_name=result_name,
        sent_score=None,
        at=at,
    )


def _load_answer_items(connection: Connection, scope: RecountScope) -> list[AnswerItem]:
    db_rows = connection.execute(
        select(_answers)
        .where(_answers.c.organization_id == scope.organization_id)
        .where(_answers.c.run_id == scope.run_id)
        .order_by(_answers.c.sequence.asc())
    ).all()
    return [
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


def _save_recount_version(  # noqa: PLR0913
    store: RunStore,
    scope: RecountScope,
    existing_result: Row[Any] | None,
    *,
    metric_name: str,
    formatted: str,
    as_percent: bool,
    reason: str,
    at: datetime,
) -> None:
    if existing_result is not None:
        if existing_result.value == formatted:
            return
        store.add_result_version(
            result_id=str(existing_result.id),
            version_id=str(uuid4()),
            value=formatted,
            source=NumberSource.COUNTED_AGAIN.value,
            reason=reason,
            at=at,
        )
        return
    result_id = str(uuid4())
    unit = "%" if (as_percent and metric_name.strip().lower() in PERCENT_METRICS) else None
    store.add_result_with_version(
        {
            "id": result_id,
            "project_id": scope.project_id,
            "run_id": scope.run_id,
            "name": metric_name,
            "value": formatted,
            "unit": unit,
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


def recount_run_answers(
    connection: Connection,
    scope: RecountScope,
    *,
    metric_name: str,
    sent_score: float | None,
    at: datetime,
) -> dict[str, Any]:
    """Deduplicate stored answers, recount score, and save a new version if changed."""
    items = _load_answer_items(connection, scope)
    dedup = deduplicate_answers(items)
    if dedup.repeated_ids:
        connection.execute(
            update(_answers)
            .where(_answers.c.organization_id == scope.organization_id)
            .where(_answers.c.run_id == scope.run_id)
            .where(_answers.c.id.in_(list(dedup.repeated_ids)))
            .values(is_repeated=True)
        )

    store = RunStore(connection, scope.organization_id)
    existing_result = store.find_result_row(scope.run_id, metric_name, lock=True)
    effective_sent = sent_score
    if effective_sent is None and existing_result is not None:
        effective_sent = _find_script_sent_value(
            connection, scope.organization_id, str(existing_result.id)
        )
    if effective_sent is None:
        previous_recount = connection.scalar(
            select(_runs.c.recount)
            .where(_runs.c.organization_id == scope.organization_id)
            .where(_runs.c.id == scope.run_id)
        )
        if isinstance(previous_recount, dict) and previous_recount.get("sent") is not None:
            effective_sent = _as_float(previous_recount.get("sent"))

    metric_lower = metric_name.strip().lower()
    as_percent = (
        metric_lower in PERCENT_METRICS
        and effective_sent is not None
        and effective_sent > PERCENT_THRESHOLD
    )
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
        .where(_runs.c.organization_id == scope.organization_id)
        .where(_runs.c.id == scope.run_id)
        .values(recount=recount_summary)
    )

    was_counted_again = (
        existing_result is not None and existing_result.source == NumberSource.COUNTED_AGAIN.value
    )
    if (
        counted is not None
        and effective_sent is not None
        and (was_counted_again or _differs_beyond_rounding(effective_sent, counted, as_percent))
    ):
        formatted = _format_recount_value(counted, effective_sent, as_percent)
        reason = (
            f"Counted again from {len(dedup.unique_rows)} unique documents "
            f"({len(dedup.repeated_ids)} repeated removed): "
            f"{effective_sent} became {formatted}."
        )
        _save_recount_version(
            store,
            scope,
            existing_result,
            metric_name=metric_name,
            formatted=formatted,
            as_percent=as_percent,
            reason=reason,
            at=at,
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
    if only is not None and only not in ALLOWED_ANSWER_FILTERS:
        raise RunInvalid(f"Unknown answer filter {only!r}. Use repeated, wrong, or missing.")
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
    """Delete private answer rows and redact prediction payloads in run_event."""
    result = connection.execute(
        delete(_answers)
        .where(_answers.c.organization_id == organization_id)
        .where(_answers.c.run_id == run_id)
    )
    # Remove raw predicted/expected answers from stored prediction event payloads too.
    event_rows = connection.execute(
        select(_events.c.id, _events.c.payload)
        .where(_events.c.organization_id == organization_id)
        .where(_events.c.run_id == run_id)
        .where(_events.c.kind == "predictions")
    ).all()
    for row in event_rows:
        payload = dict(row.payload or {})
        payload["rows"] = []
        payload["answers_deleted"] = True
        connection.execute(
            update(_events)
            .where(_events.c.organization_id == organization_id)
            .where(_events.c.id == row.id)
            .values(payload=payload)
        )
    return int(result.rowcount or 0)


def _as_text(value: object) -> str | None:
    return str(value) if value is not None else None


def _as_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(str(value))
    except ValueError:
        return None
    return parsed if isfinite(parsed) else None
