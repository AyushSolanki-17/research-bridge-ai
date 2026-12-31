"""The response of comparing several runs."""

from typing import Any

from pydantic import BaseModel

from research_bridge_server.runs.models import (
    RunComparison,
    RunState,
)


class ExcludedRunResponse(BaseModel):
    """A not_valid run excluded from comparison averages."""

    id: str
    number: int
    state: RunState
    reason: str | None


class ComparedRunRowResponse(BaseModel):
    """One row in a comparison answer."""

    id: str
    number: int
    state: RunState
    commit: str | None
    seed: int | None
    settings: dict[str, Any]
    results: dict[str, str | None]


class RunComparisonResponse(BaseModel):
    """Side-by-side comparison of runs."""

    runs: list[ComparedRunRowResponse]
    result_columns: list[str]
    differing_settings: dict[str, dict[str, Any]]
    averages: dict[str, float | None]
    excluded_runs: list[ExcludedRunResponse]

    @classmethod
    def of(cls, comparison: RunComparison) -> "RunComparisonResponse":
        """Build the answer for a run comparison."""
        return cls(
            runs=[
                ComparedRunRowResponse(
                    id=row.id,
                    number=row.number,
                    state=row.state,
                    commit=row.commit,
                    seed=row.seed,
                    settings=row.settings,
                    results=row.results,
                )
                for row in comparison.runs
            ],
            result_columns=list(comparison.result_columns),
            differing_settings=comparison.differing_settings,
            averages=comparison.averages,
            excluded_runs=[
                ExcludedRunResponse(
                    id=item.id,
                    number=item.number,
                    state=item.state,
                    reason=item.reason,
                )
                for item in comparison.excluded_runs
            ],
        )
