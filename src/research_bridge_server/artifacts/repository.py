"""Reads and writes artifacts and their versions for one organization."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Row, insert, select, update

from research_bridge_server.artifacts.models import (
    Artifact,
    ArtifactKind,
    ArtifactLinks,
    ArtifactLocation,
    ArtifactState,
    ArtifactVersion,
)
from research_bridge_server.database.tables.artifacts import (
    artifact_versions_table,
    artifacts_table,
)
from research_bridge_server.database.tables.claims import claims_table
from research_bridge_server.database.tables.decisions import decisions_table
from research_bridge_server.database.tables.runs import runs_table
from research_bridge_server.database.tables.tickets import tickets_table

_LINKED_TABLES = {
    "tickets": tickets_table,
    "runs": runs_table,
    "claims": claims_table,
    "decisions": decisions_table,
}


class ArtifactRepository:
    """Repository of artifacts. Sees only records of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def list_for_project(
        self, project_id: str, *, kind: ArtifactKind | None = None
    ) -> list[Artifact]:
        """Return all artifacts in a project, newest updated first."""
        query = (
            select(artifacts_table)
            .where(artifacts_table.c.organization_id == self._org)
            .where(artifacts_table.c.project_id == project_id)
        )
        if kind is not None:
            query = query.where(artifacts_table.c.kind == kind.value)
        rows = self._conn.execute(query.order_by(artifacts_table.c.updated_at.desc())).all()
        versions = self._versions_for([row.id for row in rows])
        return [_to_artifact(row, tuple(versions[row.id])) for row in rows]

    def find(self, artifact_id: str) -> Artifact | None:
        """Return one artifact with all its versions, or None."""
        row = self._conn.execute(
            select(artifacts_table)
            .where(artifacts_table.c.organization_id == self._org)
            .where(artifacts_table.c.id == artifact_id)
        ).first()
        if row is None:
            return None
        versions = self._versions_for([artifact_id])
        return _to_artifact(row, tuple(versions[artifact_id]))

    def add(self, artifact: Artifact, created_by: str, now: datetime) -> None:
        """Insert a new artifact row."""
        self._conn.execute(
            insert(artifacts_table).values(
                id=artifact.id,
                organization_id=self._org,
                project_id=artifact.project_id,
                created_by=created_by,
                created_at=now,
                updated_at=now,
                **_artifact_values(artifact),
            )
        )

    def save(self, artifact: Artifact, now: datetime) -> None:
        """Update an existing artifact row."""
        self._conn.execute(
            update(artifacts_table)
            .where(artifacts_table.c.organization_id == self._org)
            .where(artifacts_table.c.id == artifact.id)
            .values(updated_at=now, **_artifact_values(artifact))
        )

    def add_version(self, version: ArtifactVersion) -> None:
        """Insert a new artifact version."""
        self._conn.execute(
            insert(artifact_versions_table).values(
                id=version.id,
                organization_id=self._org,
                artifact_id=version.artifact_id,
                number=version.number,
                content_hash=version.content_hash,
                content_type=version.content_type,
                filename=version.filename,
                size_bytes=version.size_bytes,
                commit_sha=version.commit_sha,
                made_by=version.made_by,
                note=version.note,
                created_at=version.created_at,
            )
        )

    def find_version(self, artifact_id: str, number: int) -> ArtifactVersion | None:
        """Return one version of an artifact, or None."""
        row = self._conn.execute(
            select(artifact_versions_table)
            .where(artifact_versions_table.c.organization_id == self._org)
            .where(artifact_versions_table.c.artifact_id == artifact_id)
            .where(artifact_versions_table.c.number == number)
        ).first()
        return _to_version(row) if row is not None else None

    def existing_link_ids(self, project_id: str, kind: str, ids: Sequence[str]) -> set[str]:
        """Return which IDs of this kind exist in this project and organization."""
        if not ids:
            return set()
        table = _LINKED_TABLES[kind]
        rows = self._conn.scalars(
            select(table.c.id)
            .where(table.c.organization_id == self._org)
            .where(table.c.project_id == project_id)
            .where(table.c.id.in_(ids))
        ).all()
        return set(rows)

    def list_linked_to_decision(self, decision_id: str) -> list[Artifact]:
        """Return decision record artifacts linked to the given research decision ID."""
        rows = self._conn.execute(
            select(artifacts_table)
            .where(artifacts_table.c.organization_id == self._org)
            .where(artifacts_table.c.kind == ArtifactKind.DECISION_RECORD.value)
            .order_by(artifacts_table.c.updated_at.desc())
        ).all()
        return [
            _to_artifact(row, ())
            for row in rows
            if decision_id in ((row.links or {}).get("decisions") or ())
        ]

    def _versions_for(self, artifact_ids: Sequence[str]) -> dict[str, list[ArtifactVersion]]:
        grouped: dict[str, list[ArtifactVersion]] = defaultdict(list)
        if not artifact_ids:
            return grouped
        rows = self._conn.execute(
            select(artifact_versions_table)
            .where(artifact_versions_table.c.organization_id == self._org)
            .where(artifact_versions_table.c.artifact_id.in_(artifact_ids))
            .order_by(artifact_versions_table.c.number)
        ).all()
        for row in rows:
            grouped[row.artifact_id].append(_to_version(row))
        return grouped


def _artifact_values(artifact: Artifact) -> dict[str, object]:
    return {
        "name": artifact.name,
        "kind": artifact.kind.value,
        "lives_in": artifact.lives_in.value,
        "address": artifact.address,
        "made_by": artifact.made_by,
        "state": artifact.state.value,
        "current_version": artifact.version,
        "last_seen_commit": artifact.last_seen_commit,
        "described_paths": list(artifact.described_paths),
        "links": {
            "tickets": list(artifact.links.tickets),
            "runs": list(artifact.links.runs),
            "claims": list(artifact.links.claims),
            "decisions": list(artifact.links.decisions),
        },
        "missing_parts": list(artifact.missing_parts),
        "replaced_by_id": artifact.replaced_by_id,
        "replaces_id": artifact.replaces_id,
        "review_comment": artifact.review_comment,
    }


def _to_artifact(row: Row[tuple[Any, ...]], versions: tuple[ArtifactVersion, ...]) -> Artifact:
    raw_links = row.links or {}
    links = ArtifactLinks(
        tickets=tuple(raw_links.get("tickets") or ()),
        runs=tuple(raw_links.get("runs") or ()),
        claims=tuple(raw_links.get("claims") or ()),
        decisions=tuple(raw_links.get("decisions") or ()),
    )
    return Artifact(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        kind=ArtifactKind(row.kind),
        lives_in=ArtifactLocation(row.lives_in),
        address=row.address,
        made_by=row.made_by,
        state=ArtifactState(row.state),
        version=row.current_version,
        versions=versions,
        last_seen_commit=row.last_seen_commit,
        described_paths=tuple(row.described_paths or ()),
        links=links,
        missing_parts=tuple(row.missing_parts or ()),
        replaced_by_id=row.replaced_by_id,
        replaces_id=row.replaces_id,
        review_comment=row.review_comment,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_version(row: Row[tuple[Any, ...]]) -> ArtifactVersion:
    return ArtifactVersion(
        id=row.id,
        artifact_id=row.artifact_id,
        number=row.number,
        content_hash=row.content_hash,
        content_type=row.content_type,
        filename=row.filename,
        size_bytes=row.size_bytes,
        commit_sha=row.commit_sha,
        made_by=row.made_by,
        note=row.note,
        created_at=row.created_at,
    )
