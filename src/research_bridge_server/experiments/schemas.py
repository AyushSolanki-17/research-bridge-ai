"""What a person or program sends to plan, update, start or conclude an experiment."""

from typing import NotRequired, TypedDict

from pydantic import with_config

from research_bridge_server.core.schemas import STRICT, Name, OptionalText, RequiredText
from research_bridge_server.experiments.models import ExperimentOutcome
from research_bridge_server.hypotheses.models import HypothesisState


@with_config(STRICT)
class DataSourceInput(TypedDict):
    """One dataset entry."""

    name: Name
    version: NotRequired[OptionalText]
    place: NotRequired[OptionalText]


@with_config(STRICT)
class MeasureInput(TypedDict):
    """One measure entry."""

    name: Name
    unit: NotRequired[OptionalText]
    better: NotRequired[OptionalText]


@with_config(STRICT)
class NewExperiment(TypedDict):
    """A new planned experiment."""

    title: Name
    goal: NotRequired[OptionalText]
    hypothesis_id: NotRequired[RequiredText | None]
    method: NotRequired[OptionalText]
    data: NotRequired[list[DataSourceInput]]
    settings: NotRequired[OptionalText]
    measures: NotRequired[list[MeasureInput]]


@with_config(STRICT)
class ExperimentChanges(TypedDict, total=False):
    """Only the fields to change on an experiment, with its current version."""

    title: Name
    goal: OptionalText
    hypothesis_id: RequiredText | None
    method: OptionalText
    data: list[DataSourceInput]
    settings: OptionalText
    measures: list[MeasureInput]
    version: int


@with_config(STRICT)
class StartExperiment(TypedDict):
    """Start a planned experiment."""

    version: int


@with_config(STRICT)
class ConcludeExperiment(TypedDict):
    """Conclude a running experiment. Updating the hypothesis state is optional."""

    outcome: ExperimentOutcome
    conclusion: RequiredText
    hypothesis_state: NotRequired[HypothesisState | None]
    version: int
