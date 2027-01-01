"""Decision records (MADR in docs/decisions/NNNN-title.md) built on artifacts."""

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime

from sqlalchemy import Connection

from research_bridge_server.artifacts.exceptions import ArtifactNotFound, ArtifactStateRefused
from research_bridge_server.artifacts.models import (
    Artifact,
    ArtifactKind,
    ArtifactLocation,
    ArtifactState,
)
from research_bridge_server.artifacts.repository import ArtifactRepository
from research_bridge_server.artifacts.service import ArtifactService
from research_bridge_server.core.identity import Person
from research_bridge_server.files.service import FileService
from research_bridge_server.projects.service import ProjectService

MAX_RECORDS_FOR_TASK = 5
_ADR_NUMBER_RE = re.compile(r"(?:^|/)(\d{4})-[^/]+\.md$")


@dataclass(frozen=True, slots=True)
class AcceptResult:
    """Outcome of accepting a decision record."""

    record: Artifact
    needs_manual_copy: bool
    copy_text: str | None


def parse_adr_number(path: str) -> int | None:
    """Extract the 4-digit MADR number from a path like docs/decisions/0002-name.md."""
    match = _ADR_NUMBER_RE.search(path.strip())
    return int(match.group(1)) if match else None


def detect_duplicate_adr_numbers(paths: list[str]) -> dict[int, list[str]]:
    """Return any MADR numbers used by more than one file path."""
    by_number: dict[int, list[str]] = defaultdict(list)
    for path in paths:
        number = parse_adr_number(path)
        if number is not None:
            by_number[number].append(path)
    return {num: items for num, items in by_number.items() if len(items) > 1}


class DecisionRecordService:
    """Manages proposed, accepted and replaced decision records."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        artifacts: ArtifactService,
    ) -> None:
        self._now = now
        self._projects = projects
        self._artifacts = artifacts
        self._repo = ArtifactRepository(connection, person.organization_id)
        self._files = FileService()

    def list_for_project(self, project_id: str) -> list[Artifact]:
        """Return all decision records in a project."""
        return self._artifacts.list_for_project(project_id, kind=ArtifactKind.DECISION_RECORD)

    def accept(
        self, record_id: str, *, text: str | None = None, can_write: bool = False
    ) -> AcceptResult:
        """Accept a proposed record; changed text without write access returns copy text."""
        current = self._require_record(record_id)
        self._projects.lock(current.project_id)
        if current.state is not ArtifactState.PROPOSED:
            raise ArtifactStateRefused(
                f"Only a proposed decision record can be accepted (current: {current.state.value})."
            )
        if text is not None and not can_write:
            # Keep proposed so changed wording is never silently lost as the old text.
            return AcceptResult(
                record=current,
                needs_manual_copy=True,
                copy_text=text,
            )
        if text is not None and can_write and current.lives_in is ArtifactLocation.HERE:
            self._artifacts.add_version(record_id, {"content": text, "note": "Accepted edit"})
        updated = replace(self._require_record(record_id), state=ArtifactState.ACCEPTED)
        self._repo.save(updated, self._now)
        if updated.replaces_id is not None:
            old = self._repo.find(updated.replaces_id)
            if old is not None and old.state is ArtifactState.ACCEPTED:
                self._repo.save(
                    replace(old, state=ArtifactState.REPLACED, replaced_by_id=updated.id),
                    self._now,
                )
        return AcceptResult(
            record=self._require_record(record_id),
            needs_manual_copy=False,
            copy_text=None,
        )

    def send_back(self, record_id: str, comment: str) -> Artifact:
        """Send a proposed decision record back with a comment."""
        current = self._require_record(record_id)
        self._projects.lock(current.project_id)
        if current.state is not ArtifactState.PROPOSED:
            raise ArtifactStateRefused("Only a proposed decision record can be sent back.")
        return self._artifacts.refuse(record_id, comment)

    def replace_record(
        self,
        record_id: str,
        *,
        name: str,
        content: str = "",
        address: str = "",
        decisions: list[str] | None = None,
    ) -> tuple[Artifact, Artifact]:
        """Mark an accepted record replaced and link it bidirectionally with the new record."""
        old = self._require_record(record_id)
        self._projects.lock(old.project_id)
        if old.state is not ArtifactState.ACCEPTED:
            raise ArtifactStateRefused("Only an accepted decision record can be replaced.")
        self._refuse_second_replacement(old)
        new_record = self._artifacts.create(
            old.project_id,
            {
                "name": name,
                "kind": ArtifactKind.DECISION_RECORD,
                "lives_in": old.lives_in,
                "address": address,
                "content": content,
                "described_paths": list(old.described_paths),
                "links": {
                    "tickets": list(old.links.tickets),
                    "runs": list(old.links.runs),
                    "claims": list(old.links.claims),
                    "decisions": decisions if decisions is not None else list(old.links.decisions),
                },
            },
            made_by="person",
            state=ArtifactState.PROPOSED,
        )
        self._repo.save(replace(new_record, replaces_id=old.id), self._now)
        # Old record stays accepted until the replacement itself is accepted.
        return self._require_record(old.id), self._require_record(new_record.id)

    def _refuse_second_replacement(self, old: Artifact) -> None:
        if any(
            item.replaces_id == old.id and item.state is ArtifactState.PROPOSED
            for item in self.list_for_project(old.project_id)
        ):
            raise ArtifactStateRefused(
                "A replacement already waits for review. Accept it or send it back first."
            )

    def propose_again(self, record_id: str) -> None:
        """Put a record that was sent back up for review again, once it has new text."""
        current = self._require_record(record_id)
        if current.state is ArtifactState.REFUSED:
            self._repo.save(replace(current, state=ArtifactState.PROPOSED), self._now)

    def accepted_for_ticket(
        self, project_id: str, ticket_id: str, changed_files: set[str] | None = None
    ) -> list[Artifact]:
        """Return at most 5 accepted decision records linked to this ticket or its files."""
        files = changed_files or set()
        matches: list[Artifact] = []
        for record in self.list_for_project(project_id):
            if record.state is not ArtifactState.ACCEPTED:
                continue
            linked = ticket_id in record.links.tickets
            touches_file = bool(files and set(record.described_paths) & files)
            if linked or touches_file:
                matches.append(record)
            if len(matches) >= MAX_RECORDS_FOR_TASK:
                break
        return matches

    def _require_record(self, record_id: str) -> Artifact:
        item = self._artifacts.get(record_id)
        if item.kind is not ArtifactKind.DECISION_RECORD:
            raise ArtifactNotFound("There is no such decision record.")
        return item


def read_accepted_decision_records(
    connection: Connection,
    organization_id: str,
    project_id: str,
    ticket_id: str,
    changed_files: set[str],
) -> list[dict[str, object]]:
    """Return up to 5 accepted decision records with their content for a task briefing."""
    from datetime import UTC

    from research_bridge_server.artifacts.dependencies import build_artifact_service

    person = Person(id="agent", organization_id=organization_id)
    now = datetime.now(UTC)
    artifacts = build_artifact_service(connection, person, now)
    dr = DecisionRecordService(
        connection, person, now, ProjectService(connection, person, now), artifacts
    )
    items = dr.accepted_for_ticket(project_id, ticket_id, changed_files)
    entries: list[dict[str, object]] = []
    for item in items:
        content = ""
        if item.version > 0:
            try:
                _, data = artifacts.get_content(item.id, item.version)
                content = data.decode("utf-8", errors="replace")
            except ArtifactNotFound:
                content = ""
        entries.append(
            {
                "id": item.id,
                "name": item.name,
                "address": item.address,
                "version": item.version,
                "content": content,
            }
        )
    return entries


def records_linked_to_decision(
    connection: Connection, organization_id: str, decision_id: str
) -> list[dict[str, str]]:
    """Return engineering decision records that link back to a research decision."""
    from research_bridge_server.artifacts.repository import ArtifactRepository

    rows = ArtifactRepository(connection, organization_id).list_linked_to_decision(decision_id)
    return [
        {"id": item.id, "name": item.name, "address": item.address, "state": item.state.value}
        for item in rows
    ]
