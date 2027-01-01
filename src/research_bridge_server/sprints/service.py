"""What a person can do with sprints. Web routes and other areas call this."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.change_history.models import ChangeKind, Value, compare
from research_bridge_server.change_history.service import ChangeHistory
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.core.identity import Person
from research_bridge_server.projects.models import Project
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.sprints.exceptions import SprintNotFound, SprintTransitionRefused
from research_bridge_server.sprints.models import (
    Sprint,
    SprintOutlook,
    SprintPlanState,
    TimelineEntry,
    assign_ticket_to_part,
    check_dates,
    split_into_parts,
)
from research_bridge_server.sprints.progress import SprintProgress
from research_bridge_server.sprints.repository import SprintRepository
from research_bridge_server.sprints.schemas import (
    CreateSprintRequest,
    FinishSprintRequest,
    UpdateSprintRequest,
)

FinishGuard = Callable[[Connection, str, str], None]
TimelineSource = Callable[[Connection, str, Project], Sequence[TimelineEntry]]


@dataclass(frozen=True, slots=True)
class SprintHooks:
    """Optional listeners and sources provided by other areas."""

    finish_guards: Sequence[FinishGuard] = ()
    timeline_sources: Sequence[TimelineSource] = ()


class SprintService:
    """Sprints of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        progress: SprintProgress,
        hooks: SprintHooks = SprintHooks(),
    ) -> None:
        self._connection = connection
        self._organization_id = person.organization_id
        self._sprints = SprintRepository(connection, person.organization_id)
        self._history = ChangeHistory(connection, person, now)
        self._projects = projects
        self._progress = progress
        self._finish_guards = hooks.finish_guards
        self._timeline_sources = hooks.timeline_sources
        self._now = now

    def list_in(self, project: Project) -> Sequence[Sprint]:
        """Return the project's sprints in order, without looking at their tickets."""
        return self._sprints.list_all(project.id)

    def find_all(self, project_id: str) -> Sequence[SprintOutlook]:
        """Return the sprints in order, with whether each can start. Raises ProjectNotFound."""
        return self._outlooks(self._projects.find(project_id))

    def find(self, sprint_id: str) -> SprintOutlook:
        """Return one sprint. Raises SprintNotFound."""
        project = self._projects.find(self._project_of(sprint_id))
        return self._outlook(project, sprint_id)

    def create(self, project_id: str, new: CreateSprintRequest) -> SprintOutlook:
        """Add a sprint after the others. Raises ProjectNotFound or InvalidInputError."""
        project = self._projects.lock(project_id)
        start_date = new.get("start_date")
        end_date = new.get("end_date")
        check_dates(start_date, end_date)
        order = len(self._sprints.list_all(project_id)) + 1
        sprint = Sprint(
            str(uuid4()),
            project_id,
            new["title"],
            new.get("goal", ""),
            order,
            start_date=start_date,
            end_date=end_date,
        )
        self._sprints.add(sprint, self._now)
        self._history.record_sprint(project_id, sprint.id, ChangeKind.CREATED, "Created")
        return self._outlook(project, sprint.id)

    def change(self, sprint_id: str, changes: UpdateSprintRequest) -> SprintOutlook:
        """Change the title, goal, dates or place. Raises SprintNotFound or InvalidInputError."""
        project = self._projects.lock(self._project_of(sprint_id))
        sprints = list(self._sprints.list_all(project.id))
        sprint = next(entry for entry in sprints if entry.id == sprint_id)
        start_date = changes.get("start_date", sprint.start_date)
        end_date = changes.get("end_date", sprint.end_date)
        check_dates(start_date, end_date)
        changed = replace(
            sprint,
            title=changes.get("title", sprint.title),
            goal=changes.get("goal", sprint.goal),
            start_date=start_date,
            end_date=end_date,
            # A place after the last one is the last one.
            order=min(changes.get("order", sprint.order), len(sprints)),
        )
        fields = compare(_readable(sprint), _readable(changed))
        if not fields:
            return self._outlook(project, sprint_id)

        sprints.remove(sprint)
        sprints.insert(changed.order - 1, changed)
        for order, entry in enumerate(sprints, start=1):
            if entry is changed or entry.order != order:
                self._sprints.save(replace(entry, order=order))
        names = ", ".join(change.field for change in fields)
        self._history.record_sprint(
            project.id, sprint_id, ChangeKind.CHANGED, f"Changed {names}", fields
        )
        return self._outlook(project, sprint_id)

    def start(self, sprint_id: str) -> SprintOutlook:
        """Start a planned sprint and fix its pull-request parts."""
        project = self._projects.lock(self._project_of(sprint_id))
        sprint = self._get(project.id, sprint_id)
        if sprint.plan_state is SprintPlanState.ACTIVE:
            return self._outlook(project, sprint_id)
        if sprint.plan_state is SprintPlanState.FINISHED:
            raise SprintTransitionRefused("This sprint is already finished and cannot start again.")
        ticket_ids = self._progress.ticket_ids_in(project, sprint_id)
        started = replace(
            sprint,
            plan_state=SprintPlanState.ACTIVE,
            started_at=self._now,
            parts=split_into_parts(ticket_ids),
        )
        self._sprints.save(started)
        self._history.record_sprint(project.id, sprint_id, ChangeKind.MOVED, "Started sprint")
        return self._outlook(project, sprint_id)

    def start_if_planned(self, sprint_id: str) -> None:
        """Start a sprint automatically when an agent begins working in it."""
        project_id = self._sprints.project_of(sprint_id)
        if project_id is None:
            return
        project = self._projects.lock(project_id)
        sprint = self._get(project.id, sprint_id)
        if sprint.plan_state is SprintPlanState.PLANNED:
            self.start(sprint_id)

    def register_ticket_in_sprint(self, project_id: str, sprint_id: str, ticket_id: str) -> None:
        """Refuse adding to a finished sprint, and place late tickets into an active part."""
        sprint = self._get(project_id, sprint_id)
        if sprint.plan_state is SprintPlanState.FINISHED:
            raise SprintTransitionRefused(
                "Cannot add or move a ticket into a finished sprint. Choose an open sprint."
            )
        if sprint.plan_state is SprintPlanState.ACTIVE:
            updated_parts = assign_ticket_to_part(sprint.parts, ticket_id)
            if updated_parts != sprint.parts:
                self._sprints.save(replace(sprint, parts=updated_parts))

    def finish(self, sprint_id: str, request: FinishSprintRequest) -> SprintOutlook:
        """Finish a sprint and move any unfinished tickets to another sprint or backlog."""
        project = self._projects.lock(self._project_of(sprint_id))
        sprint = self._get(project.id, sprint_id)
        if sprint.plan_state is SprintPlanState.FINISHED:
            raise SprintTransitionRefused("This sprint is already finished.")
        for guard in self._finish_guards:
            guard(self._connection, self._organization_id, sprint_id)
        sprints = self._sprints.list_all(project.id)
        target = _resolve_target(sprints, sprint_id, request["move_unfinished_to"])
        dest_label = "backlog" if target is None else self._get(project.id, target).title
        moved_ids = self._progress.move_unfinished(project, sprint_id, target)
        move_note = f"Moved from {sprint.title} to {dest_label}"
        for ticket_id in moved_ids:
            self._history.record_ticket(project.id, ticket_id, ChangeKind.MOVED, move_note)
            if target is not None:
                self.register_ticket_in_sprint(project.id, target, ticket_id)
        finished = replace(sprint, plan_state=SprintPlanState.FINISHED, finished_at=self._now)
        self._sprints.save(finished)
        count = len(moved_ids)
        note = f"Finished sprint (moved {count} unfinished)" if count else "Finished sprint"
        self._history.record_sprint(project.id, sprint_id, ChangeKind.MOVED, note)
        return self._outlook(project, sprint_id)

    def timeline(self, project_id: str) -> Sequence[TimelineEntry]:
        """Return dated sprints, milestones and paper deadlines in date order."""
        project = self._projects.find(project_id)
        entries: list[TimelineEntry] = []
        extra: list[TimelineEntry] = []
        for source in self._timeline_sources:
            extra.extend(source(self._connection, self._organization_id, project))
        replaced = {entry.replaces_id for entry in extra if entry.replaces_id is not None}
        for sprint in self._sprints.list_all(project.id):
            when = sprint.start_date or sprint.end_date
            if when is not None:
                entries.append(
                    TimelineEntry(
                        kind="sprint",
                        id=sprint.id,
                        title=sprint.title,
                        date=when,
                        end_date=sprint.end_date,
                        status=sprint.plan_state.value,
                    )
                )
        for milestone in project.milestones:
            if milestone.due_on is not None and milestone.id not in replaced:
                entries.append(
                    TimelineEntry(
                        kind="milestone",
                        id=milestone.id,
                        title=milestone.name,
                        date=milestone.due_on,
                        status="done" if milestone.done_at else "open",
                    )
                )
        entries.extend(extra)
        entries.sort(key=lambda entry: (entry.date, entry.kind, entry.title))
        return entries

    def _get(self, project_id: str, sprint_id: str) -> Sprint:
        return next(entry for entry in self._sprints.list_all(project_id) if entry.id == sprint_id)

    def _project_of(self, sprint_id: str) -> str:
        project_id = self._sprints.project_of(sprint_id)
        if project_id is None:
            raise SprintNotFound("There is no such sprint. It may be in another organization.")
        return project_id

    def _outlooks(self, project: Project) -> Sequence[SprintOutlook]:
        return self._progress.outlooks(project, self.list_in(project))

    def _outlook(self, project: Project, sprint_id: str) -> SprintOutlook:
        return next(entry for entry in self._outlooks(project) if entry.sprint.id == sprint_id)


def _resolve_target(sprints: Sequence[Sprint], sprint_id: str, destination: str) -> str | None:
    cleaned = destination.strip()
    if not cleaned:
        raise InvalidInputError(
            "Choose where unfinished tickets go: 'backlog' or another sprint ID."
        )
    if cleaned == "backlog":
        return None
    if cleaned == sprint_id:
        raise InvalidInputError("Unfinished tickets cannot stay in the sprint you finish.")
    target = next((entry for entry in sprints if entry.id == cleaned), None)
    if target is None:
        raise SprintNotFound("There is no such destination sprint in this project.")
    if target.plan_state is SprintPlanState.FINISHED:
        raise SprintTransitionRefused(
            "That sprint is finished. Choose an unfinished sprint or 'backlog'."
        )
    return cleaned


def _readable(sprint: Sprint) -> dict[str, Value]:
    return {
        "title": sprint.title,
        "goal": sprint.goal,
        "order": sprint.order,
        "start_date": sprint.start_date.isoformat() if sprint.start_date else None,
        "end_date": sprint.end_date.isoformat() if sprint.end_date else None,
    }
