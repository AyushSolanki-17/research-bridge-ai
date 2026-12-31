"""Reads and writes projects with their milestones."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import (
    Connection,
    Row,
    Select,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as insert_or_skip

from research_bridge_server.database.tables.projects import milestones_table, projects_table
from research_bridge_server.projects.models import Milestone, Project, ProjectKind, ProjectState

# The migrations own the full definition. This names only what the queries use.


class ProjectRepository:
    """Repository of projects. It sees only the records of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_all(self, state: ProjectState = ProjectState.ACTIVE) -> Sequence[Project]:
        """Return every project in the given state, by name."""
        return self._read(
            self._select()
            .where(projects_table.c.state == state)
            .order_by(func.lower(projects_table.c.name), projects_table.c.id)
        )

    def find(self, project_id: str, *, lock: bool = False) -> Project | None:
        """Return one project. With `lock`, nobody else can change it before we are done."""
        query = self._select().where(projects_table.c.id == project_id)
        found = self._read(query.with_for_update() if lock else query)
        return found[0] if found else None

    def add(self, project: Project, created_by: str, created_at: datetime) -> bool:
        """Save a new project. Returns False if its short name is in use."""
        new_row = insert_or_skip(projects_table).values(
            id=project.id,
            organization_id=self._organization_id,
            name=project.name,
            short_name=project.short_name,
            goal=project.goal,
            kind=project.kind,
            uses_epics=project.uses_epics,
            state=project.state,
            archived_at=project.archived_at,
            deleted_at=project.deleted_at,
            created_at=created_at,
            created_by=created_by,
        )
        saved = new_row.on_conflict_do_nothing(index_elements=["organization_id", "short_name"])
        # A skipped row returns nothing.
        return self._connection.scalar(saved.returning(projects_table.c.id)) is not None

    def save(self, project: Project) -> None:
        """Write what can change about a project. Lock it first."""
        self._connection.execute(
            update(projects_table)
            .where(projects_table.c.organization_id == self._organization_id)
            .where(projects_table.c.id == project.id)
            .values(
                name=project.name,
                goal=project.goal,
                kind=project.kind,
                uses_epics=project.uses_epics,
                state=project.state,
                archived_at=project.archived_at,
                deleted_at=project.deleted_at,
            )
        )

    def add_milestone(self, project_id: str, milestone: Milestone, created_at: datetime) -> None:
        """Save a new milestone."""
        self._connection.execute(
            insert(milestones_table).values(
                id=milestone.id,
                organization_id=self._organization_id,
                project_id=project_id,
                name=milestone.name,
                due_on=milestone.due_on,
                done_at=milestone.done_at,
                created_at=created_at,
            )
        )

    def save_milestone(self, milestone: Milestone) -> None:
        """Write a changed milestone. Lock its project first."""
        self._connection.execute(
            update(milestones_table)
            .where(milestones_table.c.organization_id == self._organization_id)
            .where(milestones_table.c.id == milestone.id)
            .values(name=milestone.name, due_on=milestone.due_on, done_at=milestone.done_at)
        )

    def delete_milestone(self, milestone_id: str) -> None:
        """Remove a milestone for good."""
        self._connection.execute(
            delete(milestones_table)
            .where(milestones_table.c.organization_id == self._organization_id)
            .where(milestones_table.c.id == milestone_id)
        )

    def _select(self) -> Select[tuple[object, ...]]:
        return select(projects_table).where(
            projects_table.c.organization_id == self._organization_id
        )

    def _read(self, query: Select[tuple[object, ...]]) -> Sequence[Project]:
        rows = self._connection.execute(query).all()
        milestones = self._milestones_of([row.id for row in rows])
        return [
            Project(
                id=row.id,
                name=row.name,
                short_name=row.short_name,
                goal=row.goal,
                kind=ProjectKind(row.kind),
                milestones=tuple(milestones[row.id]),
                uses_epics=bool(row.uses_epics),
                state=ProjectState(row.state),
                archived_at=row.archived_at,
                deleted_at=row.deleted_at,
            )
            for row in rows
        ]

    def _milestones_of(self, project_ids: Sequence[str]) -> dict[str, list[Milestone]]:
        rows = self._connection.execute(
            select(milestones_table)
            .where(milestones_table.c.organization_id == self._organization_id)
            .where(milestones_table.c.project_id.in_(project_ids))
            .order_by(
                milestones_table.c.due_on.nulls_last(),
                milestones_table.c.created_at,
                milestones_table.c.id,
            )
        )
        found: dict[str, list[Milestone]] = defaultdict(list)
        for row in rows:
            found[row.project_id].append(_to_milestone(row))
        return found


def _to_milestone(row: Row[tuple[object, ...]]) -> Milestone:
    return Milestone(id=row.id, name=row.name, due_on=row.due_on, done_at=row.done_at)
