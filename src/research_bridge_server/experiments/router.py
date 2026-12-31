"""The web addresses of experiments."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.experiments.models import (
    Experiment,
    ExperimentOutcome,
    ExperimentState,
)
from research_bridge_server.experiments.schemas import (
    ConcludeExperiment,
    ExperimentChanges,
    NewExperiment,
    StartExperiment,
)
from research_bridge_server.experiments.service import ExperimentService
from research_bridge_server.projects.router import Projects
from research_bridge_server.research.router import Research

router = APIRouter(prefix="/api", tags=["experiments"])


class DataSourceAnswer(BaseModel):
    """One dataset entry."""

    name: str
    version: str
    place: str


class MeasureAnswer(BaseModel):
    """One measure entry."""

    name: str
    unit: str
    better: str


class ExperimentAnswer(BaseModel):
    """An experiment as the web app shows it."""

    id: str
    title: str
    goal: str
    hypothesis_id: str | None
    method: str
    data: list[DataSourceAnswer]
    settings: str
    measures: list[MeasureAnswer]
    state: ExperimentState
    outcome: ExperimentOutcome | None
    conclusion: str | None
    plan_version: int
    warnings: list[str]
    version: int

    @classmethod
    def of(cls, experiment: Experiment) -> "ExperimentAnswer":
        """Build the answer for an experiment."""
        return cls(
            id=experiment.id,
            title=experiment.title,
            goal=experiment.goal,
            hypothesis_id=experiment.hypothesis_id,
            method=experiment.method,
            data=[
                DataSourceAnswer(name=d.name, version=d.version, place=d.place)
                for d in experiment.data
            ],
            settings=experiment.settings,
            measures=[
                MeasureAnswer(name=m.name, unit=m.unit, better=m.better)
                for m in experiment.measures
            ],
            state=experiment.state,
            outcome=experiment.outcome,
            conclusion=experiment.conclusion,
            plan_version=experiment.plan_version,
            warnings=[],
            version=experiment.version,
        )


def experiment_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    research: Research,
) -> ExperimentService:
    """Give a route, or another area, the service for this request."""
    return ExperimentService(transaction, person, now, projects, research)


type Experiments = Annotated[ExperimentService, Depends(experiment_service)]


@router.get("/projects/{project_id}/experiments")
def list_experiments(project_id: str, experiments: Experiments) -> list[ExperimentAnswer]:
    """Every experiment of a project, newest first."""
    return [ExperimentAnswer.of(item) for item in experiments.list_all(project_id)]


@router.post("/projects/{project_id}/experiments", status_code=201)
def create_experiment(
    project_id: str, new: NewExperiment, experiments: Experiments
) -> ExperimentAnswer:
    """Plan a new experiment."""
    return ExperimentAnswer.of(experiments.create(project_id, new))


@router.get("/experiments/{experiment_id}")
def show_experiment(experiment_id: str, experiments: Experiments) -> ExperimentAnswer:
    """One experiment."""
    return ExperimentAnswer.of(experiments.find(experiment_id))


@router.patch("/experiments/{experiment_id}")
def change_experiment(
    experiment_id: str, changes: ExperimentChanges, experiments: Experiments
) -> ExperimentAnswer:
    """Change only the fields that are sent."""
    return ExperimentAnswer.of(experiments.change(experiment_id, changes))


@router.post("/experiments/{experiment_id}/start")
def start_experiment(
    experiment_id: str, body: StartExperiment, experiments: Experiments
) -> ExperimentAnswer:
    """Start a planned experiment."""
    return ExperimentAnswer.of(experiments.start(experiment_id, body))


@router.post("/experiments/{experiment_id}/conclude")
def conclude_experiment(
    experiment_id: str, body: ConcludeExperiment, experiments: Experiments
) -> ExperimentAnswer:
    """Conclude a running experiment."""
    return ExperimentAnswer.of(experiments.conclude(experiment_id, body))
