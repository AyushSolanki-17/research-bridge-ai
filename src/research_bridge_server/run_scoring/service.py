"""Counts a run's score again from its answers and saves a new version if it differs."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from math import isfinite
from typing import Any

from sqlalchemy import Connection, Row

from research_bridge_server.run_scoring.exceptions import AnswerFilterUnknown
from research_bridge_server.run_scoring.models import (
    AnswerCounts,
    AnswerFilter,
    NewAnswer,
    ScoredRun,
)
from research_bridge_server.run_scoring.repository import AnswerRepository
from research_bridge_server.run_scoring.scores import (
    PERCENT_METRICS,
    SUPPORTED_METRICS,
    compute_score,
    differs_beyond_rounding,
    format_score,
    is_percent,
)
from research_bridge_server.runs.models import NewResult, NumberSource
from research_bridge_server.runs.result_recounts import ResultRecounts, SentResult


class ScoringService:
    """Answers and recounts of one organization, inside one transaction."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._answers = AnswerRepository(connection, organization_id)
        self._results = ResultRecounts(connection, organization_id)

    def add_answers(self, run: ScoredRun, event: Mapping[str, Any], at: datetime) -> None:
        """Save the answers of a `predictions` event, then recount the score.

        A script can send its answers in parts. It is counted once the last part is there.
        """
        rows = event.get("rows")
        hides_text = bool(event.get("only_right_or_wrong", False))
        answers = [
            _to_answer(row, hides_text=hides_text)
            for row in (rows if isinstance(rows, list) else [])
            if isinstance(row, dict) and "document_id" in row
        ]
        self._answers.add_all(run.project_id, run.run_id, answers, at)
        if event.get("more") is True:
            return
        name = self._name_of_score(run.run_id, event.get("metric"))
        self._recount(run, name, _as_float(event.get("sent_score")), at)

    def recount_for_result(self, run: ScoredRun, name: str, at: datetime) -> None:
        """Recount after a script sent a score, if its answers came first."""
        if not self._answers.has_any(run.run_id):
            return
        previous = self._results.last_of(run.run_id)
        is_other_score = previous is not None and previous.get("name") != name
        if is_other_score and name.lower() not in SUPPORTED_METRICS:
            return
        self._recount(run, name, None, at)

    def list_answers(self, run_id: str, only: str | None) -> Sequence[Row[tuple[Any, ...]]]:
        """Return the answers of a run. Find the run first. Raises AnswerFilterUnknown."""
        if only is not None and only not in set(AnswerFilter):
            raise AnswerFilterUnknown(
                f"Unknown answer filter {only!r}. Use repeated, wrong, or missing."
            )
        return self._answers.list_all(run_id, AnswerFilter(only) if only is not None else None)

    def delete_answers(self, run_id: str) -> None:
        """Delete private answers, also from the stored events. The score stays."""
        self._answers.delete_all(run_id)
        self._results.clear_sent_answers(run_id)

    def _name_of_score(self, run_id: str, wanted: object) -> str:
        """Use the name in the event, else the run's only result."""
        if isinstance(wanted, str) and wanted.strip():
            return wanted.strip()
        names = self._results.names_of(run_id)
        return names[0] if len(names) == 1 else "accuracy"

    def _recount(self, run: ScoredRun, name: str, sent_score: float | None, at: datetime) -> None:
        self._answers.mark_repeated(run.run_id)
        counts = self._answers.count(run.run_id)
        existing = self._results.find(run.run_id, name)
        sent = self._sent_score(run.run_id, existing, sent_score)
        as_percent = is_percent(name, sent)
        counted, problem = compute_score(
            name, self._answers.list_last(run.run_id), as_percent=as_percent
        )
        self._results.save_summary(run.run_id, _summarize(name, sent, counted, counts, problem))
        if counted is None or sent is None:
            return
        # A value that was recounted once must follow later answers, also back to the sent score.
        was_counted = existing is not None and existing.was_counted_again
        if not was_counted and not differs_beyond_rounding(sent, counted, as_percent=as_percent):
            return
        value = format_score(counted, sent, as_percent=as_percent)
        is_share = name.strip().lower() in PERCENT_METRICS
        self._results.save_value(
            existing,
            NewResult(
                project_id=run.project_id,
                run_id=run.run_id,
                name=name,
                value=value,
                source=NumberSource.COUNTED_AGAIN,
                reason=(
                    f"Counted again from {counts.documents} unique documents "
                    f"({counts.repeated} repeated removed): {sent} became {value}."
                ),
                at=at,
                unit="%" if as_percent and is_share else None,
            ),
        )

    def _sent_score(
        self, run_id: str, existing: SentResult | None, sent_score: float | None
    ) -> float | None:
        """Return the score that the script reported: now, first, or before the last recount."""
        if sent_score is not None:
            return sent_score
        first = _as_float(existing.first_sent_value) if existing is not None else None
        if first is not None:
            return first
        return _as_float((self._results.last_of(run_id) or {}).get("sent"))


def _summarize(
    name: str, sent: float | None, counted: float | None, counts: AnswerCounts, problem: str | None
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "name": name,
        "sent": sent,
        "counted": counted,
        "answers": counts.answers,
        "documents": counts.documents,
        "repeated": counts.repeated,
        "missing": counts.missing,
    }
    return summary if problem is None else {**summary, "message": problem}


def _to_answer(row: Mapping[str, Any], *, hides_text: bool) -> NewAnswer:
    is_missing = bool(row.get("missing", False))
    predicted = None if hides_text or is_missing else _as_text(row.get("predicted"))
    expected = None if hides_text or is_missing else _as_text(row.get("expected"))
    is_right = row.get("right")
    if not isinstance(is_right, bool):
        both_known = predicted is not None and expected is not None
        is_right = predicted == expected if both_known else None
    return NewAnswer(
        document_id=str(row["document_id"]),
        predicted=predicted,
        expected=expected,
        is_right=None if is_missing else is_right,
        is_missing=is_missing,
    )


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
