"""The web addresses of experiments."""

from fastapi import APIRouter

from research_bridge_server.experiments.dependencies import Experiments
from research_bridge_server.experiments.schemas import (
    ConcludeExperimentRequest,
    CreateExperimentRequest,
    ExperimentResponse,
    StartExperimentRequest,
    UpdateExperimentRequest,
)

router = APIRouter(prefix="/api", tags=["experiments"])


@router.get("/projects/{project_id}/experiments")
def list_experiments(project_id: str, experiments: Experiments) -> list[ExperimentResponse]:
    """Every experiment of a project, newest first."""
    return [ExperimentResponse.of(item) for item in experiments.list_all(project_id)]


@router.post("/projects/{project_id}/experiments", status_code=201)
def create_experiment(
    project_id: str, new: CreateExperimentRequest, experiments: Experiments
) -> ExperimentResponse:
    """Plan a new experiment."""
    return ExperimentResponse.of(experiments.create(project_id, new))


@router.get("/experiments/{experiment_id}")
def show_experiment(experiment_id: str, experiments: Experiments) -> ExperimentResponse:
    """One experiment."""
    return ExperimentResponse.of(experiments.find(experiment_id))


@router.patch("/experiments/{experiment_id}")
def change_experiment(
    experiment_id: str, changes: UpdateExperimentRequest, experiments: Experiments
) -> ExperimentResponse:
    """Change only the fields that are sent."""
    return ExperimentResponse.of(experiments.change(experiment_id, changes))


@router.post("/experiments/{experiment_id}/start")
def start_experiment(
    experiment_id: str, body: StartExperimentRequest, experiments: Experiments
) -> ExperimentResponse:
    """Start a planned experiment."""
    return ExperimentResponse.of(experiments.start(experiment_id, body))


@router.post("/experiments/{experiment_id}/conclude")
def conclude_experiment(
    experiment_id: str, body: ConcludeExperimentRequest, experiments: Experiments
) -> ExperimentResponse:
    """Conclude a running experiment."""
    return ExperimentResponse.of(experiments.conclude(experiment_id, body))
