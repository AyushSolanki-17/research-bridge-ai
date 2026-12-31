"""What a person can do with experiments."""

import logging
from collections.abc import Sequence
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.experiments.exceptions import (
    ExperimentChanged,
    ExperimentNotFound,
)
from research_bridge_server.experiments.models import (
    DataSource,
    Experiment,
    ExperimentState,
    Measure,
)
from research_bridge_server.experiments.repository import ExperimentRepository
from research_bridge_server.experiments.schemas import (
    ConcludeExperimentRequest,
    CreateExperimentRequest,
    StartExperimentRequest,
    UpdateExperimentRequest,
)
from research_bridge_server.hypotheses.exceptions import HypothesisNotFound
from research_bridge_server.hypotheses.service import HypothesisService
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService

logger = logging.getLogger(__name__)


class ExperimentService:
    """Experiments of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        hypotheses: HypothesisService,
    ) -> None:
        self._store = ExperimentRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects
        self._hypotheses = hypotheses

    def list_all(self, project_id: str) -> Sequence[Experiment]:
        """Return every experiment in a project, newest first."""
        self._projects.find(project_id)
        return self._store.list_all(project_id)

    def find(self, experiment_id: str) -> Experiment:
        """Return one experiment. Raises ExperimentNotFound."""
        found = self._store.find(experiment_id)
        if found is None:
            raise ExperimentNotFound(
                "There is no such experiment. It may be in another organization."
            )
        return found

    def create(self, project_id: str, new: CreateExperimentRequest) -> Experiment:
        """Plan a new experiment."""
        self._require_research(project_id)
        hypothesis_id = new.get("hypothesis_id")
        if hypothesis_id is not None:
            self._require_hypothesis_in_project(project_id, hypothesis_id)
        experiment = Experiment(
            id=str(uuid4()),
            project_id=project_id,
            title=new["title"],
            goal=new.get("goal", ""),
            hypothesis_id=hypothesis_id,
            method=new.get("method", ""),
            data=_to_data(new.get("data")),
            settings=new.get("settings", ""),
            measures=_to_measures(new.get("measures")),
            state=ExperimentState.PLANNED,
            outcome=None,
            conclusion=None,
            plan_version=1,
            version=1,
        )
        self._store.add(experiment, created_by=self._person.id, created_at=self._now)
        logger.info("experiment created", extra={"experiment_id": experiment.id})
        return experiment

    def change(self, experiment_id: str, changes: UpdateExperimentRequest) -> Experiment:
        """Update an experiment plan. After start, archives the old plan_version."""
        current = self._lock_and_check_version(experiment_id, changes.get("version"))
        self._require_research(current.project_id)
        hypothesis_id = changes.get("hypothesis_id", current.hypothesis_id)
        if hypothesis_id is not None:
            self._require_hypothesis_in_project(current.project_id, hypothesis_id)
        next_plan_version = current.plan_version
        plan_changed = any(
            key in changes
            for key in ("title", "goal", "hypothesis_id", "method", "data", "settings", "measures")
        )
        if plan_changed and current.state is not ExperimentState.PLANNED:
            self._store.save_plan_version(current, saved_by=self._person.id, saved_at=self._now)
            next_plan_version += 1
        updated = Experiment(
            id=current.id,
            project_id=current.project_id,
            title=changes.get("title", current.title),
            goal=changes.get("goal", current.goal),
            hypothesis_id=hypothesis_id,
            method=changes.get("method", current.method),
            data=_to_data(changes["data"]) if "data" in changes else current.data,
            settings=changes.get("settings", current.settings),
            measures=_to_measures(changes["measures"])
            if "measures" in changes
            else current.measures,
            state=current.state,
            outcome=current.outcome,
            conclusion=current.conclusion,
            plan_version=next_plan_version,
            version=current.version + 1,
        )
        updated.check_plan_still_complete()
        if not self._store.save(updated, expected_version=current.version):
            raise ExperimentChanged(
                "This experiment changed since you opened it. Reload the page and try again."
            )
        logger.info("experiment changed", extra={"experiment_id": experiment_id})
        return updated

    def start(self, experiment_id: str, body: StartExperimentRequest) -> Experiment:
        """Start a planned experiment if it has a hypothesis and at least one measure."""
        current = self._lock_and_check_version(experiment_id, body["version"])
        self._require_research(current.project_id)
        current.check_can_start()
        updated = Experiment(
            id=current.id,
            project_id=current.project_id,
            title=current.title,
            goal=current.goal,
            hypothesis_id=current.hypothesis_id,
            method=current.method,
            data=current.data,
            settings=current.settings,
            measures=current.measures,
            state=ExperimentState.RUNNING,
            outcome=None,
            conclusion=None,
            plan_version=current.plan_version,
            version=current.version + 1,
        )
        if not self._store.save(updated, expected_version=current.version):
            raise ExperimentChanged(
                "This experiment changed since you opened it. Reload the page and try again."
            )
        logger.info("experiment started", extra={"experiment_id": experiment_id})
        return updated

    def conclude(self, experiment_id: str, body: ConcludeExperimentRequest) -> Experiment:
        """Conclude a running experiment. Changes hypothesis_state only if asked."""
        current = self._lock_and_check_version(experiment_id, body["version"])
        self._require_research(current.project_id)
        current.check_can_conclude(body["outcome"], body["conclusion"])
        updated = Experiment(
            id=current.id,
            project_id=current.project_id,
            title=current.title,
            goal=current.goal,
            hypothesis_id=current.hypothesis_id,
            method=current.method,
            data=current.data,
            settings=current.settings,
            measures=current.measures,
            state=ExperimentState.CONCLUDED,
            outcome=body["outcome"],
            conclusion=body["conclusion"],
            plan_version=current.plan_version,
            version=current.version + 1,
        )
        if not self._store.save(updated, expected_version=current.version):
            raise ExperimentChanged(
                "This experiment changed since you opened it. Reload the page and try again."
            )
        hypothesis_state = body.get("hypothesis_state")
        if hypothesis_state is not None and current.hypothesis_id is not None:
            hypothesis = self._hypotheses.find(current.hypothesis_id)
            self._hypotheses.change(
                hypothesis.id,
                {"state": hypothesis_state, "version": hypothesis.version},
            )
        logger.info("experiment concluded", extra={"experiment_id": experiment_id})
        return updated

    def _lock_and_check_version(self, experiment_id: str, version: int | None) -> Experiment:
        if version is None:
            raise ExperimentChanged(
                "Include the current version to change this experiment. Reload the page."
            )
        current = self._store.find(experiment_id, lock=True)
        if current is None:
            raise ExperimentNotFound(
                "There is no such experiment. It may be in another organization."
            )
        if current.version != version:
            raise ExperimentChanged(
                "This experiment changed since you opened it. Reload the page and try again."
            )
        return current

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)

    def _require_hypothesis_in_project(self, project_id: str, hypothesis_id: str) -> None:
        hypothesis = self._hypotheses.find(hypothesis_id)
        if hypothesis.project_id != project_id:
            raise HypothesisNotFound("There is no such hypothesis in this project.")


def _to_data(raw: Sequence[object] | None) -> tuple[DataSource, ...]:
    if not raw:
        return ()
    result: list[DataSource] = []
    for item in raw:
        if isinstance(item, dict):
            result.append(
                DataSource(
                    name=str(item["name"]),
                    version=str(item.get("version", "")),
                    place=str(item.get("place", "")),
                )
            )
    return tuple(result)


def _to_measures(raw: Sequence[object] | None) -> tuple[Measure, ...]:
    if not raw:
        return ()
    result: list[Measure] = []
    for item in raw:
        if isinstance(item, dict):
            result.append(
                Measure(
                    name=str(item["name"]),
                    unit=str(item.get("unit", "")),
                    better=str(item.get("better", "")),
                )
            )
    return tuple(result)
