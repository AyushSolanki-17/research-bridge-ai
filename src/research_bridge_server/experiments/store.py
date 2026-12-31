"""Reads and writes experiments and their saved plan versions."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Row,
    Select,
    Table,
    Text,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.experiments.models import (
    DataSource,
    Experiment,
    ExperimentOutcome,
    ExperimentState,
    Measure,
)

_metadata = MetaData()

_experiments = Table(
    "experiments",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("title", Text),
    Column("goal", Text),
    Column("hypothesis_id", Text),
    Column("method", Text),
    Column("data", JSONB),
    Column("settings", Text),
    Column("measures", JSONB),
    Column("state", Text),
    Column("outcome", Text),
    Column("conclusion", Text),
    Column("plan_version", Integer),
    Column("version", Integer),
    Column("created_at", DateTime(timezone=True)),
    Column("created_by", Text),
)

_plan_versions = Table(
    "experiment_plan_versions",
    _metadata,
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("experiment_id", Text),
    Column("plan_version", Integer),
    Column("snapshot", JSONB),
    Column("saved_at", DateTime(timezone=True)),
    Column("saved_by", Text),
)


class ExperimentStore:
    """Repository of experiments. It sees only one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_all(self, project_id: str) -> Sequence[Experiment]:
        """Return every experiment in a project, newest first."""
        query = (
            select(_experiments)
            .where(_experiments.c.organization_id == self._organization_id)
            .where(_experiments.c.project_id == project_id)
            .order_by(_experiments.c.created_at.desc(), _experiments.c.id.desc())
        )
        return [_to_experiment(row) for row in self._connection.execute(query)]

    def find(self, experiment_id: str, *, lock: bool = False) -> Experiment | None:
        """Return one experiment, or None if missing in this organization."""
        query: Select[tuple[Any, ...]] = (
            select(_experiments)
            .where(_experiments.c.organization_id == self._organization_id)
            .where(_experiments.c.id == experiment_id)
        )
        row = self._connection.execute(query.with_for_update() if lock else query).first()
        return _to_experiment(row) if row else None

    def add(self, experiment: Experiment, created_by: str, created_at: datetime) -> None:
        """Save a new experiment."""
        self._connection.execute(
            insert(_experiments).values(
                id=experiment.id,
                organization_id=self._organization_id,
                project_id=experiment.project_id,
                title=experiment.title,
                goal=experiment.goal,
                hypothesis_id=experiment.hypothesis_id,
                method=experiment.method,
                data=[
                    {"name": d.name, "version": d.version, "place": d.place}
                    for d in experiment.data
                ],
                settings=experiment.settings,
                measures=[
                    {"name": m.name, "unit": m.unit, "better": m.better}
                    for m in experiment.measures
                ],
                state=experiment.state,
                outcome=experiment.outcome,
                conclusion=experiment.conclusion,
                plan_version=experiment.plan_version,
                version=experiment.version,
                created_at=created_at,
                created_by=created_by,
            )
        )

    def save(self, experiment: Experiment, expected_version: int) -> bool:
        """Write an updated experiment. Returns False if the version is old."""
        result = self._connection.execute(
            update(_experiments)
            .where(_experiments.c.organization_id == self._organization_id)
            .where(_experiments.c.id == experiment.id)
            .where(_experiments.c.version == expected_version)
            .values(
                title=experiment.title,
                goal=experiment.goal,
                hypothesis_id=experiment.hypothesis_id,
                method=experiment.method,
                data=[
                    {"name": d.name, "version": d.version, "place": d.place}
                    for d in experiment.data
                ],
                settings=experiment.settings,
                measures=[
                    {"name": m.name, "unit": m.unit, "better": m.better}
                    for m in experiment.measures
                ],
                state=experiment.state,
                outcome=experiment.outcome,
                conclusion=experiment.conclusion,
                plan_version=experiment.plan_version,
                version=experiment.version,
            )
        )
        return result.rowcount == 1

    def save_plan_version(
        self,
        experiment: Experiment,
        saved_by: str,
        saved_at: datetime,
    ) -> None:
        """Archive the previous plan snapshot when an experiment changes after starting."""
        self._connection.execute(
            insert(_plan_versions).values(
                organization_id=self._organization_id,
                project_id=experiment.project_id,
                experiment_id=experiment.id,
                plan_version=experiment.plan_version,
                snapshot=experiment.plan_snapshot(),
                saved_at=saved_at,
                saved_by=saved_by,
            )
        )

    def list_plan_versions(self, experiment_id: str) -> Sequence[dict[str, object]]:
        """Return archived plan snapshots for an experiment, oldest first."""
        rows = self._connection.execute(
            select(_plan_versions.c.plan_version, _plan_versions.c.snapshot)
            .where(_plan_versions.c.organization_id == self._organization_id)
            .where(_plan_versions.c.experiment_id == experiment_id)
            .order_by(_plan_versions.c.plan_version.asc())
        )
        return [{"plan_version": row.plan_version, "snapshot": row.snapshot} for row in rows]


def _to_experiment(row: Row[tuple[Any, ...]]) -> Experiment:
    return Experiment(
        id=row.id,
        project_id=row.project_id,
        title=row.title,
        goal=row.goal,
        hypothesis_id=row.hypothesis_id,
        method=row.method,
        data=tuple(
            DataSource(name=d["name"], version=d["version"], place=d["place"]) for d in row.data
        ),
        settings=row.settings,
        measures=tuple(
            Measure(name=m["name"], unit=m["unit"], better=m["better"]) for m in row.measures
        ),
        state=ExperimentState(row.state),
        outcome=ExperimentOutcome(row.outcome) if row.outcome is not None else None,
        conclusion=row.conclusion,
        plan_version=row.plan_version,
        version=row.version,
    )
