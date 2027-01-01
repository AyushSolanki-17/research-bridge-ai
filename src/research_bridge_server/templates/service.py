"""Business rules for templates and guidelines."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.artifacts.models import ArtifactKind
from research_bridge_server.core.exceptions import InvalidInputError, NotFoundError
from research_bridge_server.core.identity import Person
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.templates.models import (
    ALLOWED_TEMPLATE_KINDS,
    DEFAULT_TEMPLATES,
    FILE_IN_FOLDER,
    FOLDER,
    MAX_GUIDELINE_WORDS,
    Guideline,
    Template,
    missing_headings,
    select_guidelines_within_budget,
)
from research_bridge_server.templates.repository import TemplateRepository
from research_bridge_server.templates.schemas import (
    CreateGuidelineRequest,
    CreateTemplateRequest,
    UpdateGuidelineRequest,
    UpdateTemplateRequest,
)


class TemplateNotFound(NotFoundError):
    """There is no such template in the person's organization."""


class GuidelineNotFound(NotFoundError):
    """There is no such guideline in the person's organization."""


class TemplateService:
    """Manages project templates (seeded with 6 defaults) and short guidelines."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
    ) -> None:
        self._person = person
        self._now = now
        self._projects = projects
        self._repo = TemplateRepository(connection, person.organization_id)

    def ensure_defaults(self, project_id: str) -> None:
        """Add the six default templates the first time a project needs templates."""
        _seed_defaults(self._repo, project_id, self._person.id, self._now)

    def template_for(self, project_id: str, kind: str) -> Template | None:
        """Return the template an agent should write this kind of artifact with."""
        self._projects.find(project_id)
        self.ensure_defaults(project_id)
        return self._repo.find_for_kind(project_id, kind)

    def list_templates(self, project_id: str, *, kind: str | None = None) -> list[Template]:
        """Return project templates, seeding defaults on first read."""
        self._projects.find(project_id)
        self.ensure_defaults(project_id)
        return self._repo.list_templates(project_id, kind=kind)

    def get_template(self, template_id: str) -> Template:
        """Return one template."""
        item = self._repo.find_template(template_id)
        if item is None:
            raise TemplateNotFound("There is no such template.")
        return item

    def create_template(self, project_id: str, new: CreateTemplateRequest) -> Template:
        """Create a new template."""
        self._projects.lock(project_id)
        self.ensure_defaults(project_id)
        name = _require_non_empty(new["name"], "Template name")
        kind = _require_valid_kind(new["kind"])
        text = _require_non_empty(new["text"], "Template text")
        item = Template(
            id=str(uuid4()),
            project_id=project_id,
            name=name,
            kind=kind,
            text=text,
            must_have=_headings(new.get("must_have", [])),
            used=0,
            lives_in=_require_safe_place(new.get("lives_in", "here")),
        )
        self._repo.add_template(item, created_by=self._person.id, now=self._now)
        return item

    def update_template(self, template_id: str, changes: UpdateTemplateRequest) -> Template:
        """Update a template."""
        current = self.get_template(template_id)
        self._projects.lock(current.project_id)
        name = (
            _require_non_empty(changes["name"], "Template name")
            if "name" in changes
            else current.name
        )
        kind = _require_valid_kind(changes["kind"]) if "kind" in changes else current.kind
        text = (
            _require_non_empty(changes["text"], "Template text")
            if "text" in changes
            else current.text
        )
        updated = replace(
            current,
            name=name,
            kind=kind,
            text=text,
            must_have=(
                _headings(changes["must_have"]) if "must_have" in changes else current.must_have
            ),
            lives_in=_require_safe_place(changes.get("lives_in", current.lives_in)).strip()
            or current.lives_in,
        )
        self._repo.save_template(updated)
        return updated

    def record_use(self, template_id: str) -> Template:
        """Increment the usage counter of a template."""
        current = self.get_template(template_id)
        updated = replace(current, used=current.used + 1)
        self._repo.save_template(updated)
        return updated

    def delete_template(self, template_id: str) -> None:
        """Delete a template."""
        if not self._repo.delete_template(template_id):
            raise TemplateNotFound("There is no such template.")

    def list_guidelines(self, project_id: str, *, given_when: str | None = None) -> list[Guideline]:
        """Return project guidelines."""
        self._projects.find(project_id)
        return self._repo.list_guidelines(project_id, given_when=given_when)

    def get_guideline(self, guideline_id: str) -> Guideline:
        """Return one guideline."""
        item = self._repo.find_guideline(guideline_id)
        if item is None:
            raise GuidelineNotFound("There is no such guideline.")
        return item

    def create_guideline(self, project_id: str, new: CreateGuidelineRequest) -> Guideline:
        """Create a guideline (capped at 300 words so agents always receive it)."""
        self._projects.lock(project_id)
        name = _require_non_empty(new["name"], "Guideline name")
        text = _require_short_guideline(new["text"])
        item = Guideline(
            id=str(uuid4()),
            project_id=project_id,
            name=name,
            text=text,
            given_when=new.get("given_when", "always").strip() or "always",
        )
        self._repo.add_guideline(item, created_by=self._person.id, now=self._now)
        return item

    def update_guideline(self, guideline_id: str, changes: UpdateGuidelineRequest) -> Guideline:
        """Update a guideline."""
        current = self.get_guideline(guideline_id)
        self._projects.lock(current.project_id)
        name = (
            _require_non_empty(changes["name"], "Guideline name")
            if "name" in changes
            else current.name
        )
        text = _require_short_guideline(changes["text"]) if "text" in changes else current.text
        updated = replace(
            current,
            name=name,
            text=text,
            given_when=changes.get("given_when", current.given_when).strip() or current.given_when,
        )
        self._repo.save_guideline(updated)
        return updated

    def delete_guideline(self, guideline_id: str) -> None:
        """Delete a guideline."""
        if not self._repo.delete_guideline(guideline_id):
            raise GuidelineNotFound("There is no such guideline.")

    def guidelines_for_work(self, project_id: str, kind: str) -> tuple[list[Guideline], bool]:
        """Return guidelines matching kind within the 300-word cap."""
        self._projects.find(project_id)
        return select_guidelines_within_budget(
            self._repo.list_guidelines(project_id, given_when=kind)
        )


def check_missing_parts(
    connection: Connection,
    organization_id: str,
    project_id: str,
    kind: ArtifactKind,
    content: str,
) -> Sequence[str]:
    """Compare artifact headings against the project's template and bump its use count."""
    repo = TemplateRepository(connection, organization_id)
    _seed_defaults(repo, project_id, "system", datetime.now(UTC))
    template = repo.find_for_kind(project_id, kind.value)
    if template is None:
        return ()
    repo.save_template(replace(template, used=template.used + 1))
    return missing_headings(content, template.must_have)


def _seed_defaults(repo: TemplateRepository, project_id: str, by: str, now: datetime) -> None:
    if not repo.claim_seeding(project_id):
        return
    for name, kind, text, must_have in DEFAULT_TEMPLATES:
        item = Template(
            id=str(uuid4()),
            project_id=project_id,
            name=name,
            kind=kind,
            text=text,
            must_have=must_have,
            used=0,
            lives_in="here",
        )
        repo.add_template(item, created_by=by, now=now)


def _headings(wanted: Sequence[str]) -> tuple[str, ...]:
    return tuple(heading.strip() for heading in wanted if heading.strip())


def _require_safe_place(place: str) -> str:
    cleaned = place.strip() or "here"
    if cleaned != "here" and not FILE_IN_FOLDER.fullmatch(cleaned):
        raise InvalidInputError(f"lives_in is 'here' or a Markdown file in {FOLDER}.")
    return cleaned


def _require_non_empty(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise InvalidInputError(f"{label} cannot be empty.")
    return cleaned


def _require_valid_kind(kind: str) -> str:
    cleaned = kind.strip()
    if cleaned not in ALLOWED_TEMPLATE_KINDS:
        allowed = ", ".join(sorted(ALLOWED_TEMPLATE_KINDS))
        raise InvalidInputError(f"Unknown template kind '{cleaned}'. Use one of: {allowed}.")
    return cleaned


def _require_short_guideline(text: str) -> str:
    cleaned = _require_non_empty(text, "Guideline text")
    words = len(cleaned.split())
    if words > MAX_GUIDELINE_WORDS:
        raise InvalidInputError(
            f"Guideline is {words} words; keep each guideline at or under {MAX_GUIDELINE_WORDS} "
            "words so agents always receive it."
        )
    return cleaned
