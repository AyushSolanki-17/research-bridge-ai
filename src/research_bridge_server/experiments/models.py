"""Experiments and the rules about starting and concluding them."""

from dataclasses import dataclass
from enum import StrEnum

from research_bridge_server.experiments.exceptions import ExperimentMoveRefused


class ExperimentState(StrEnum):
    """Where an experiment stands."""

    PLANNED = "planned"
    RUNNING = "running"
    CONCLUDED = "concluded"


class ExperimentOutcome(StrEnum):
    """What a concluded experiment showed."""

    SUPPORTS = "supports"
    DOES_NOT_SUPPORT = "does_not_support"
    UNCLEAR = "unclear"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class DataSource:
    """One dataset used by an experiment."""

    name: str
    version: str
    place: str


@dataclass(frozen=True, slots=True)
class Measure:
    """One metric tracked by an experiment."""

    name: str
    unit: str
    better: str


@dataclass(frozen=True, slots=True)
class Experiment:
    """An experiment plan, its state, and what it showed."""

    id: str
    project_id: str
    title: str
    goal: str
    hypothesis_id: str | None
    method: str
    data: tuple[DataSource, ...]
    settings: str
    measures: tuple[Measure, ...]
    state: ExperimentState
    outcome: ExperimentOutcome | None
    conclusion: str | None
    plan_version: int
    version: int

    def check_can_start(self) -> None:
        """Starting needs planned state, a hypothesis, and at least one measure."""
        if self.state is not ExperimentState.PLANNED:
            raise ExperimentMoveRefused("Only a planned experiment can be started.")
        if not self.hypothesis_id:
            raise ExperimentMoveRefused(
                "An experiment needs a hypothesis before it can start. Set hypothesis_id first."
            )
        if not self.measures:
            raise ExperimentMoveRefused(
                "An experiment needs at least one measure before it can start. Add a measure first."
            )

    def check_plan_still_complete(self) -> None:
        """A started experiment keeps a hypothesis and at least one measure."""
        if self.state is ExperimentState.PLANNED:
            return
        if not self.hypothesis_id or not self.measures:
            raise ExperimentMoveRefused(
                "A started experiment keeps its hypothesis and at least one measure. "
                "Change them instead of removing them."
            )

    def check_can_conclude(self, outcome: ExperimentOutcome | None, conclusion: str | None) -> None:
        """Concluding needs running state, an outcome, and a conclusion."""
        if self.state is not ExperimentState.RUNNING:
            raise ExperimentMoveRefused("Only a running experiment can be concluded.")
        if outcome is None:
            raise ExperimentMoveRefused("Choose an outcome before concluding the experiment.")
        if not (conclusion and conclusion.strip()):
            raise ExperimentMoveRefused("Write a conclusion before concluding the experiment.")

    def plan_snapshot(self) -> dict[str, object]:
        """Return the plan fields as a JSON-safe snapshot."""
        return {
            "title": self.title,
            "goal": self.goal,
            "hypothesis_id": self.hypothesis_id,
            "method": self.method,
            "data": [{"name": d.name, "version": d.version, "place": d.place} for d in self.data],
            "settings": self.settings,
            "measures": [
                {"name": m.name, "unit": m.unit, "better": m.better} for m in self.measures
            ],
        }
