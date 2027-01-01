"""What a person can do with links between records."""

import logging
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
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
    RecordHasLinks,
)
from research_bridge_server.traceability.field_link_repository import FieldLinkRepository
from research_bridge_server.traceability.graph import Node, ends_of, find_connected, without_repeats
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
from research_bridge_server.traceability.record_repository import RecordRepository
from research_bridge_server.traceability.repository import LinkRepository
from research_bridge_server.traceability.schemas import CreateLinkRequest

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
        self._store = LinkRepository(connection, person.organization_id)
        self._fields = FieldLinkRepository(connection, person.organization_id)
        self._records = RecordRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects

    def create(self, project_id: str, new: CreateLinkRequest) -> Link:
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

    def require_no_links(self, kind: RecordKind, record_id: str, name: str) -> None:
        """Raise RecordHasLinks if somebody linked this record to another one."""
        if self._store.has_links_for(kind, record_id):
            raise RecordHasLinks(
                f"This {name} is linked to other records. Remove its links before deleting it."
            )

    def groups_for(self, kind: RecordKind, record_id: str) -> Sequence[LinkGroup]:
        """Return every record linked to (kind, record_id), grouped by kind."""
        record = self._require_record(kind, record_id)
        node = (kind, record_id)
        links = without_repeats(
            list(self._store.for_record(kind, record_id)),
            self._fields.of_record(record.project_id, kind, record_id),
        )
        others = [(link, *_other_end(link, node)) for link in links]
        summaries = self._summaries(other for _, other, _ in others)
        grouped: dict[RecordKind, list[LinkItem]] = defaultdict(list)
        for link, other, direction in others:
            other_kind, other_id = other
            summary = summaries.get(other)
            grouped[other_kind].append(
                LinkItem(
                    link_id=link.id or None,
                    id=other_id,
                    title=summary.title if summary else other_id,
                    state=summary.state if summary else None,
                    direction=direction,
                )
            )
        return [LinkGroup(kind=k, items=tuple(items)) for k, items in grouped.items()]

    def linked_to_tickets(
        self, ticket_ids: Collection[str], kinds: Collection[RecordKind]
    ) -> Mapping[str, Sequence[tuple[RecordKind, RecordSummary]]]:
        """Return, by ticket ID, the records of these kinds that people linked to the ticket."""
        if not ticket_ids:
            return {}
        pairs: list[tuple[str, Node]] = []
        for link in self._store.of_tickets(ticket_ids):
            first, second = ends_of(link)
            for (kind, record_id), other in ((first, second), (second, first)):
                if kind is RecordKind.TICKET and other[0] in kinds:
                    pairs.append((record_id, other))
        summaries = self._summaries(other for _, other in pairs)
        found: dict[str, list[tuple[RecordKind, RecordSummary]]] = defaultdict(list)
        for ticket_id, other in pairs:
            if other in summaries:
                found[ticket_id].append((other[0], summaries[other]))
        return found

    def trace(self, kind: RecordKind, record_id: str) -> Sequence[TraceStep]:
        """Walk links across the project and report every trace step."""
        project_id = self._require_record(kind, record_id).project_id
        links = without_repeats(
            self._store.for_project(project_id), self._fields.in_project(project_id)
        )
        connected, direct = find_connected((kind, record_id), links)
        summaries = self._summaries(connected)
        by_step: dict[str, list[TraceItem]] = defaultdict(list)
        for node in sorted(connected):
            summary = summaries.get(node)
            by_step[node[0].value].append(
                TraceItem(
                    id=node[1],
                    kind=node[0].value,
                    title=summary.title if summary else node[1],
                    state=summary.state if summary else None,
                    extended=node not in direct,
                )
            )
        return [
            TraceStep(
                step=step,
                status="recorded" if by_step.get(step) else "not recorded",
                items=tuple(by_step.get(step, ())),
            )
            for step in TRACE_STEPS
        ]

    def tickets_without_reason(self, project_id: str) -> list[dict[str, str]]:
        """List tickets without their own reason or a link to a research reason.

        Returns an empty list when research is turned off on the project.
        """
        project = self._projects.find(project_id)
        if Part.RESEARCH not in project.parts:
            return []
        return [
            {
                "id": row.id,
                "key": f"{project.short_name}-{row.number}",
                "title": row.title,
                "state": row.state,
            }
            for row in self._store.tickets_without_reason(project_id)
        ]

    def require_in_project(
        self, project_id: str, kinds: Collection[RecordKind], record_ids: Collection[str]
    ) -> None:
        """Raise LinkedRecordNotFound unless each ID is a record of these kinds in the project."""
        found = {
            record_id
            for kind in kinds
            for record_id, summary in self._records.summaries(kind, record_ids).items()
            if summary.project_id == project_id
        }
        if not set(record_ids) <= found:
            raise LinkedRecordNotFound("There is no such record in this project.")

    def _summaries(self, nodes: Iterable[Node]) -> dict[Node, RecordSummary]:
        ids: dict[RecordKind, set[str]] = defaultdict(set)
        for kind, record_id in nodes:
            ids[kind].add(record_id)
        return {
            (kind, record_id): summary
            for kind, record_ids in ids.items()
            for record_id, summary in self._records.summaries(kind, record_ids).items()
        }

    def _require_record(self, kind: RecordKind, record_id: str) -> RecordSummary:
        found = self._records.summaries(kind, [record_id])
        summary = found.get(record_id)
        if summary is None:
            raise LinkedRecordNotFound(
                f"There is no such {kind.value}. It may be in another organization."
            )
        return summary


def _other_end(link: Link, node: Node) -> tuple[Node, str]:
    """Return the record on the other side of a link, and the direction towards it."""
    source, target = ends_of(link)
    return (target, "out") if source == node else (source, "in")
