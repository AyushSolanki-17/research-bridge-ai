"""What a person can do with links between records."""

import logging
from collections import defaultdict, deque
from collections.abc import Sequence
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.traceability.exceptions import (
    CrossProjectLinkRefused,
    LinkAlreadyExists,
    LinkedRecordNotFound,
    LinkNotFound,
)
from research_bridge_server.traceability.fields import field_links
from research_bridge_server.traceability.models import (
    TRACE_STEPS,
    Link,
    LinkGroup,
    LinkItem,
    RecordKind,
    RecordSummary,
    TraceItem,
    TraceStep,
    is_research_link,
    require_pair_allowed,
)
from research_bridge_server.traceability.registry import resolve_records
from research_bridge_server.traceability.repository import LinkRepository
from research_bridge_server.traceability.schemas import NewLink

logger = logging.getLogger(__name__)


class LinkService:
    """Links of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
    ) -> None:
        self._connection = connection
        self._organization_id = person.organization_id
        self._store = LinkRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects

    def create(self, project_id: str, new: NewLink) -> Link:
        """Create a link between two records in the same project."""
        project = self._projects.lock(project_id)
        from_kind = new["from_kind"]
        to_kind = new["to_kind"]
        if is_research_link(from_kind, to_kind):
            project.require_part(Part.RESEARCH)
        require_pair_allowed(from_kind, to_kind)
        from_record = self._require_record(from_kind, new["from_id"])
        to_record = self._require_record(to_kind, new["to_id"])
        if from_record.project_id != project_id or to_record.project_id != project_id:
            raise CrossProjectLinkRefused("Both linked records must belong to the same project.")
        link = Link(
            id=str(uuid4()),
            project_id=project_id,
            from_kind=from_kind,
            from_id=new["from_id"],
            to_kind=to_kind,
            to_id=new["to_id"],
            meaning=new.get("meaning", ""),
            created_by=self._person.id,
            created_at=self._now,
        )
        if not self._store.add(link):
            raise LinkAlreadyExists("These two records are already linked.")
        logger.info("link created", extra={"link_id": link.id})
        return link

    def delete(self, link_id: str) -> None:
        """Delete a link."""
        link = self._store.find(link_id)
        if link is None:
            raise LinkNotFound("There is no such link. It may be in another organization.")
        if is_research_link(link.from_kind, link.to_kind):
            self._projects.lock(link.project_id).require_part(Part.RESEARCH)
        self._store.delete(link_id)
        logger.info("link deleted", extra={"link_id": link_id})

    def groups_for(self, kind: RecordKind, record_id: str) -> Sequence[LinkGroup]:
        """Return every record linked to (kind, record_id), grouped by kind."""
        record = self._require_record(kind, record_id)
        node = (kind, record_id)
        links = [
            link
            for link in self._all_links(record.project_id)
            if node in ((link.from_kind, link.from_id), (link.to_kind, link.to_id))
        ]
        ids_by_kind: dict[RecordKind, list[str]] = defaultdict(list)
        entries: list[tuple[Link, RecordKind, str, str]] = []
        for link in links:
            if link.from_kind == kind and link.from_id == record_id:
                other_kind, other_id, direction = link.to_kind, link.to_id, "out"
            else:
                other_kind, other_id, direction = link.from_kind, link.from_id, "in"
            ids_by_kind[other_kind].append(other_id)
            entries.append((link, other_kind, other_id, direction))
        summaries: dict[tuple[RecordKind, str], RecordSummary] = {}
        for other_kind, ids in ids_by_kind.items():
            resolved = resolve_records(self._connection, self._organization_id, other_kind, ids)
            for other_id, summary in resolved.items():
                summaries[(other_kind, other_id)] = summary
        grouped: dict[RecordKind, list[LinkItem]] = defaultdict(list)
        for link, other_kind, other_id, direction in entries:
            other_summary = summaries.get((other_kind, other_id))
            title = other_summary.title if other_summary else other_id
            state = other_summary.state if other_summary else None
            grouped[other_kind].append(
                LinkItem(
                    link_id=link.id or None,
                    id=other_id,
                    title=title,
                    state=state,
                    direction=direction,
                )
            )
        return [LinkGroup(kind=k, items=tuple(items)) for k, items in grouped.items()]

    def trace(self, kind: RecordKind, record_id: str) -> Sequence[TraceStep]:
        """Walk links across the project and report every trace step."""
        start = self._require_record(kind, record_id)
        links = self._all_links(start.project_id)
        node = (kind, record_id)
        down = [((link.from_kind, link.from_id), (link.to_kind, link.to_id)) for link in links]
        up = [(target, source) for source, target in down]
        direct = _reachable(node, up) | _reachable(node, down)
        visited = _reachable(node, up + down)
        ids_by_kind: dict[RecordKind, list[str]] = defaultdict(list)
        for node_kind, node_id in visited:
            ids_by_kind[node_kind].append(node_id)
        by_step = self._trace_items_by_step(ids_by_kind, direct)
        return [
            TraceStep(
                step=step,
                status="recorded" if by_step.get(step) else "not recorded",
                items=tuple(by_step.get(step, ())),
            )
            for step in TRACE_STEPS
        ]

    def _all_links(self, project_id: str) -> list[Link]:
        """Return stored links, then those that fields make and no stored link repeats."""
        stored = self._store.for_project(project_id)
        stored.sort(key=lambda link: (link.created_at, link.id), reverse=True)
        joined = {
            frozenset({(link.from_kind, link.from_id), (link.to_kind, link.to_id)})
            for link in stored
        }
        fields = field_links(self._connection, self._organization_id, project_id)
        return stored + [
            link
            for link in fields
            if frozenset({(link.from_kind, link.from_id), (link.to_kind, link.to_id)}) not in joined
        ]

    def _trace_items_by_step(
        self, ids_by_kind: dict[RecordKind, list[str]], direct: set[tuple[RecordKind, str]]
    ) -> dict[str, list[TraceItem]]:
        by_step: dict[str, list[TraceItem]] = defaultdict(list)
        for node_kind, ids in ids_by_kind.items():
            resolved = resolve_records(self._connection, self._organization_id, node_kind, ids)
            for node_id in sorted(ids):
                summary = resolved.get(node_id)
                by_step[node_kind.value].append(
                    TraceItem(
                        id=node_id,
                        kind=node_kind.value,
                        title=summary.title if summary else node_id,
                        state=summary.state if summary else None,
                        extended=(node_kind, node_id) not in direct,
                    )
                )
        return by_step

    def tickets_without_reason(self, project_id: str) -> list[dict[str, str]]:
        """List tickets without their own reason or a link to a research reason.

        Returns an empty list when research is turned off on the project.
        """
        project = self._projects.find(project_id)
        if Part.RESEARCH not in project.parts:
            return []
        linked = self._store.ticket_ids_with_reason_links(project_id)
        rows = self._store.tickets_without_reason_rows(project_id, linked)
        return [
            {
                "id": row["id"],
                "key": f"{project.short_name}-{row['number']}",
                "title": row["title"],
                "state": row["state"],
            }
            for row in rows
        ]

    def _require_record(self, kind: RecordKind, record_id: str) -> RecordSummary:
        found = resolve_records(self._connection, self._organization_id, kind, [record_id])
        summary = found.get(record_id)
        if summary is None:
            raise LinkedRecordNotFound(
                f"There is no such {kind.value}. It may be in another organization."
            )
        return summary


def _reachable(
    start: tuple[RecordKind, str],
    edges: Sequence[tuple[tuple[RecordKind, str], tuple[RecordKind, str]]],
) -> set[tuple[RecordKind, str]]:
    """Return the start and every record that the edges lead to from it."""
    following: dict[tuple[RecordKind, str], list[tuple[RecordKind, str]]] = defaultdict(list)
    for source, target in edges:
        following[source].append(target)
    visited = {start}
    queue = deque([start])
    while queue:
        for neighbor in following.get(queue.popleft(), ()):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(neighbor)
    return visited
