"""Requests and responses of experiments."""

from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT, Name, OptionalText, RequiredText
from research_bridge_server.experiments.models import (
    Experiment,
    ExperimentOutcome,
    ExperimentState,
)
from research_bridge_server.hypotheses.models import HypothesisState


@with_config(STRICT)
class DataSourceRequest(TypedDict):
    """One dataset entry."""

    name: Name
    version: NotRequired[OptionalText]
    place: NotRequired[OptionalText]


@with_config(STRICT)
class MeasureRequest(TypedDict):
    """One measure entry."""

    name: Name
    unit: NotRequired[OptionalText]
    better: NotRequired[OptionalText]


@with_config(STRICT)
class CreateExperimentRequest(TypedDict):
    """A new planned experiment."""

    title: Name
    goal: NotRequired[OptionalText]
    hypothesis_id: NotRequired[RequiredText | None]
    method: NotRequired[OptionalText]
    data: NotRequired[list[DataSourceRequest]]
    settings: NotRequired[OptionalText]
    measures: NotRequired[list[MeasureRequest]]


@with_config(STRICT)
class UpdateExperimentRequest(TypedDict, total=False):
    """Only the fields to change on an experiment, with its current version."""

    title: Name
    goal: OptionalText
    hypothesis_id: RequiredText | None
    method: OptionalText
    data: list[DataSourceRequest]
    settings: OptionalText
    measures: list[MeasureRequest]
    version: int


@with_config(STRICT)
class StartExperimentRequest(TypedDict):
    """Start a planned experiment."""

    version: int


@with_config(STRICT)
class ConcludeExperimentRequest(TypedDict):
    """Conclude a running experiment. Updating the hypothesis state is optional."""

    outcome: ExperimentOutcome
    conclusion: RequiredText
    hypothesis_state: NotRequired[HypothesisState | None]
    version: int


class DataSourceResponse(BaseModel):
    """One dataset entry."""

    name: str
    version: str
    place: str


class MeasureResponse(BaseModel):
    """One measure entry."""

    name: str
    unit: str
    better: str


class ExperimentResponse(BaseModel):
    """An experiment as a caller gets it."""

    id: str
    title: str
    goal: str
    hypothesis_id: str | None
    method: str
    data: list[DataSourceResponse]
    settings: str
    measures: list[MeasureResponse]
    state: ExperimentState
    outcome: ExperimentOutcome | None
    conclusion: str | None
    plan_version: int
    warnings: list[str]
    version: int

    @classmethod
    def of(cls, experiment: Experiment) -> "ExperimentResponse":
        """Build the answer for an experiment."""
        return cls(
            id=experiment.id,
            title=experiment.title,
            goal=experiment.goal,
            hypothesis_id=experiment.hypothesis_id,
            method=experiment.method,
            data=[
                DataSourceResponse(name=d.name, version=d.version, place=d.place)
                for d in experiment.data
            ],
            settings=experiment.settings,
            measures=[
                MeasureResponse(name=m.name, unit=m.unit, better=m.better)
                for m in experiment.measures
            ],
            state=experiment.state,
            outcome=experiment.outcome,
            conclusion=experiment.conclusion,
            plan_version=experiment.plan_version,
            warnings=[],
            version=experiment.version,
        )
