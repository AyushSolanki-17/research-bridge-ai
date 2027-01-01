"""Business rules for versioned artifacts."""

import base64
import binascii
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.artifacts.builder import (
    ContentInput,
    StoredContent,
    build_artifact,
    build_version,
    to_links,
)
from research_bridge_server.artifacts.exceptions import ArtifactNotFound, ArtifactStateRefused
from research_bridge_server.artifacts.models import (
    Artifact,
    ArtifactKind,
    ArtifactLocation,
    ArtifactState,
    ArtifactVersion,
    check_guide_outdated,
)
from research_bridge_server.artifacts.repository import ArtifactRepository
from research_bridge_server.artifacts.schemas import (
    AddVersionRequest,
    CreateArtifactRequest,
    UpdateArtifactRequest,
)
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.core.identity import Person
from research_bridge_server.files.secrets_scan import scan_for_secrets
from research_bridge_server.files.service import FileService
from research_bridge_server.projects.service import ProjectService

MissingPartsChecker = Callable[[Connection, str, str, ArtifactKind, str], Sequence[str]]
ChangedFilesProvider = Callable[[Connection, str, str], set[str]]


@dataclass(frozen=True, slots=True)
class ArtifactHooks:
    """Optional hooks injected by other areas (templates, changed files)."""

    missing_parts_checker: MissingPartsChecker | None = None
    changed_files_provider: ChangedFilesProvider | None = None


class ArtifactService:
    """Manages artifacts and their versions for one organization."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        files: FileService,
        hooks: ArtifactHooks = ArtifactHooks(),
    ) -> None:
        self._conn = connection
        self._org = person.organization_id
        self._person = person
        self._now = now
        self._projects = projects
        self._files = files
        self._repo = ArtifactRepository(connection, person.organization_id)
        self._hooks = hooks

    def list_for_project(
        self, project_id: str, *, kind: ArtifactKind | None = None
    ) -> list[Artifact]:
        """Return all artifacts in a project, flagging outdated guides."""
        self._projects.find(project_id)
        items = self._repo.list_for_project(project_id, kind=kind)
        return [self._with_outdated(item) for item in items]

    def get(self, artifact_id: str) -> Artifact:
        """Return one artifact with its versions and outdated flag."""
        item = self._repo.find(artifact_id)
        if item is None:
            raise ArtifactNotFound("There is no such artifact. It may be in another organization.")
        return self._with_outdated(item)

    def create(
        self,
        project_id: str,
        new: CreateArtifactRequest,
        *,
        made_by: str = "person",
        state: ArtifactState = ArtifactState.ACCEPTED,
    ) -> Artifact:
        """Create a new artifact and its first version."""
        self._projects.lock(project_id)
        name = new["name"].strip()
        if not name:
            raise InvalidInputError("Artifact name cannot be empty.")
        lives_in = new.get("lives_in", ArtifactLocation.HERE)
        if lives_in is ArtifactLocation.LINK and not new.get("address", "").strip():
            raise InvalidInputError("A linked artifact requires an address.")
        _scan_text_field(name)
        _scan_text_field(new.get("note", ""))
        self._check_links(project_id, new.get("links"))
        stored = self._store_content(
            project_id,
            new["kind"],
            lives_in,
            ContentInput(
                content=new.get("content", ""),
                content_base64=new.get("content_base64"),
                content_type=new.get("content_type", "text/markdown"),
                filename=new.get("filename", name),
                commit_sha=new.get("last_seen_commit"),
                note=new.get("note", ""),
            ),
        )
        artifact_id = str(uuid4())
        version = build_version(artifact_id, 1, stored, made_by, self._now)
        artifact = build_artifact(
            (artifact_id, project_id, name), new, (version, stored), (made_by, state, self._now)
        )
        self._repo.add(artifact, created_by=self._person.id, now=self._now)
        self._repo.add_version(version)
        return self.get(artifact_id)

    def update(self, artifact_id: str, changes: UpdateArtifactRequest) -> Artifact:
        """Update artifact metadata or links."""
        current = self.get(artifact_id)
        self._projects.lock(current.project_id)
        if (
            current.state is ArtifactState.ACCEPTED
            and current.kind is ArtifactKind.DECISION_RECORD
            and changes.get("kind", current.kind) is not ArtifactKind.DECISION_RECORD
        ):
            raise ArtifactStateRefused(
                "An accepted decision record cannot change kind. Replace it instead."
            )
        if "name" in changes:
            _scan_text_field(changes["name"])
        if "links" in changes:
            self._check_links(current.project_id, changes["links"])
        updated = replace(
            current,
            name=changes.get("name", current.name).strip() or current.name,
            kind=changes.get("kind", current.kind),
            address=changes.get("address", current.address).strip(),
            last_seen_commit=changes.get("last_seen_commit", current.last_seen_commit),
            described_paths=(
                tuple(changes["described_paths"])
                if "described_paths" in changes
                else current.described_paths
            ),
            links=to_links(changes["links"]) if "links" in changes else current.links,
        )
        self._repo.save(updated, self._now)
        return self.get(artifact_id)

    def add_version(
        self, artifact_id: str, request: AddVersionRequest, *, made_by: str = "person"
    ) -> Artifact:
        """Save a new version of an artifact."""
        current = self.get(artifact_id)
        self._projects.lock(current.project_id)
        if current.state is ArtifactState.ACCEPTED and current.kind is ArtifactKind.DECISION_RECORD:
            raise ArtifactStateRefused(
                "An accepted decision record cannot be edited. Replace it with a new one."
            )
        _scan_text_field(request.get("note", ""))
        next_number = current.version + 1
        stored = self._store_content(
            current.project_id,
            current.kind,
            current.lives_in,
            ContentInput(
                content=request.get("content", ""),
                content_base64=request.get("content_base64"),
                content_type=request.get("content_type", "text/markdown"),
                filename=request.get("filename", current.name),
                commit_sha=request.get("commit_sha"),
                note=request.get("note", ""),
            ),
        )
        version = build_version(artifact_id, next_number, stored, made_by, self._now)
        self._repo.add_version(version)
        self._repo.save(
            replace(
                current,
                version=next_number,
                last_seen_commit=stored.commit_sha or current.last_seen_commit,
                missing_parts=stored.missing,
            ),
            self._now,
        )
        return self.get(artifact_id)

    def get_content(self, artifact_id: str, number: int) -> tuple[ArtifactVersion, bytes]:
        """Return metadata and raw bytes for one version."""
        self.get(artifact_id)
        version = self._repo.find_version(artifact_id, number)
        if version is None:
            raise ArtifactNotFound(f"Artifact version {number} does not exist.")
        if version.content_hash is None:
            return version, b""
        data = self._files.read(version.content_hash)
        if data is None:
            raise ArtifactNotFound("The stored content file for this version is missing.")
        return version, data

    def accept(self, artifact_id: str, comment: str = "") -> Artifact:
        """Accept a proposed artifact."""
        current = self.get(artifact_id)
        self._projects.lock(current.project_id)
        if current.state is not ArtifactState.PROPOSED:
            raise ArtifactStateRefused(
                f"Only a proposed artifact can be accepted (current: {current.state.value})."
            )
        updated = replace(current, state=ArtifactState.ACCEPTED, review_comment=comment.strip())
        self._repo.save(updated, self._now)
        return self.get(artifact_id)

    def refuse(self, artifact_id: str, comment: str = "") -> Artifact:
        """Refuse a proposed artifact."""
        current = self.get(artifact_id)
        self._projects.lock(current.project_id)
        if current.state is not ArtifactState.PROPOSED:
            raise ArtifactStateRefused(
                f"Only a proposed artifact can be refused (current: {current.state.value})."
            )
        updated = replace(current, state=ArtifactState.REFUSED, review_comment=comment.strip())
        self._repo.save(updated, self._now)
        return self.get(artifact_id)

    def _check_links(self, project_id: str, links: object) -> None:
        if not isinstance(links, dict):
            return
        ticket_ids = [str(tid) for tid in (links.get("tickets") or ())]
        if ticket_ids:
            found = self._repo.existing_ticket_ids(project_id, ticket_ids)
            missing = [tid for tid in ticket_ids if tid not in found]
            if missing:
                raise InvalidInputError(f"Unknown ticket link(s) in this project: {missing}.")

    def _store_content(
        self,
        project_id: str,
        kind: ArtifactKind,
        lives_in: ArtifactLocation,
        data: ContentInput,
    ) -> StoredContent:
        if lives_in is not ArtifactLocation.HERE:
            return StoredContent(
                None, 0, (), data.content_type, data.filename, data.commit_sha, data.note
            )
        raw = _decode_content_bytes(data)
        digest, size = self._files.save(data.filename, data.content_type, raw)
        missing: tuple[str, ...] = ()
        if self._hooks.missing_parts_checker is not None and not data.content_base64:
            missing = tuple(
                self._hooks.missing_parts_checker(
                    self._conn, self._org, project_id, kind, data.content
                )
            )
        return StoredContent(
            digest, size, missing, data.content_type, data.filename, data.commit_sha, data.note
        )

    def _with_outdated(self, artifact: Artifact) -> Artifact:
        if artifact.kind is not ArtifactKind.GUIDE or not artifact.described_paths:
            return artifact
        if self._hooks.changed_files_provider is None:
            return artifact
        changed = self._hooks.changed_files_provider(self._conn, self._org, artifact.id)
        outdated = check_guide_outdated(artifact.described_paths, artifact.address, changed)
        return replace(artifact, may_be_outdated=outdated)


def _scan_text_field(value: str) -> None:
    if not value:
        return
    try:
        encoded = value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise InvalidInputError("Text contains invalid Unicode characters.") from error
    scan_for_secrets(encoded)


def _decode_content_bytes(data: ContentInput) -> bytes:
    if data.content_base64 is not None:
        try:
            return base64.b64decode(data.content_base64, validate=True)
        except (binascii.Error, ValueError) as error:
            raise InvalidInputError("content_base64 is not valid base64 data.") from error
    try:
        return data.content.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise InvalidInputError("Content contains invalid Unicode characters.") from error
