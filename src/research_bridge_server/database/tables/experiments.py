"""The tables of experiments, as the newest migration leaves them."""

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.database.tables.metadata import metadata

experiments_table = Table(
    "experiments",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("goal", Text, nullable=False),
    Column("hypothesis_id", Text),
    Column("method", Text, nullable=False),
    Column("data", JSONB, nullable=False),
    Column("settings", Text, nullable=False),
    Column("measures", JSONB, nullable=False),
    Column("state", Text, nullable=False),
    Column("outcome", Text),
    Column("conclusion", Text),
    Column("plan_version", Integer, nullable=False),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", Text, nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="experiments_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "hypothesis_id"],
        ["hypotheses.project_id", "hypotheses.id"],
        name="experiments_project_id_hypothesis_id_fkey",
    ),
    UniqueConstraint("project_id", "id", name="experiments_project_id_id_key"),
    Index("experiments_by_project", "organization_id", "project_id", "created_at", "id"),
)

experiment_plan_versions_table = Table(
    "experiment_plan_versions",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("experiment_id", Text, nullable=False),
    Column("plan_version", Integer, nullable=False),
    Column("snapshot", JSONB, nullable=False),
    Column("saved_at", DateTime(timezone=True), nullable=False),
    Column("saved_by", Text, nullable=False),
    UniqueConstraint(
        "experiment_id",
        "plan_version",
        name="experiment_plan_versions_experiment_id_plan_version_key",
    ),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="experiment_plan_versions_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "experiment_id"],
        ["experiments.project_id", "experiments.id"],
        name="experiment_plan_versions_project_id_experiment_id_fkey",
    ),
)
