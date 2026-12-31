"""Rules for agent research reads and suggestions, shared by web routes and MCP tools."""

from collections.abc import Sequence
from datetime import datetime
from functools import partial
from uuid import uuid4

from anyio import from_thread
from sqlalchemy import Connection

from research_bridge_server.agents.exceptions import AgentForbidden
from research_bridge_server.agents.models import MAX_ITEMS, MAX_TEXT_LENGTH, AgentTaskRow
from research_bridge_server.agents.service import AgentService
from research_bridge_server.claims.models import NoRunsProvider
from research_bridge_server.claims.service import ClaimService
from research_bridge_server.core.exceptions import InputInvalid, NotFound, RefusedByRule
from research_bridge_server.core.identity import Person
from research_bridge_server.paper_search.openalex_client import DOI, OpenAlex
from research_bridge_server.project_papers.exceptions import InvalidDoi
from research_bridge_server.project_papers.models import ProjectPaper
from research_bridge_server.project_papers.service import LibraryService
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.research.service import ResearchService
from research_bridge_server.suggestions.models import Suggestion, SuggestionKind, SuggestionState
from research_bridge_server.suggestions.repository import SuggestionRepository
from research_bridge_server.traceability.models import RecordKind
from research_bridge_server.traceability.service import LinkService


class SuggestionNotFound(NotFound):
    """The suggestion does not exist in this organization."""


class SuggestionAlreadyDecided(RefusedByRule):
    """The suggestion was already accepted or refused."""


class SuggestionService:
    """Read linked research context for agents and manage person review of suggestions."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        *,
        allowed_project_ids: frozenset[str] | None = None,
        connection_id: str | None = None,
    ) -> None:
        self._store = SuggestionRepository(connection, person.organization_id)
        self._agents = AgentService(
            connection,
            person,
            now,
            allowed_project_ids=allowed_project_ids,
            connection_id=connection_id,
        )
        self._projects = ProjectService(connection, person, now)
        self._research = ResearchService(connection, person, now, self._projects)
        self._library = LibraryService(connection, person, now, self._projects, self._research)
        self._claims = ClaimService(
            connection, person, now, self._projects, self._library, NoRunsProvider()
        )
        self._links = LinkService(connection, person, now, self._projects)
        self._person = person
        self._now = now

    def get_research_context(self, task_id: str) -> dict[str, object]:
        """Return only research records linked to this task's ticket. No PDFs, notes, or runs."""
        row = self._research_task(self._agents.visible_task(task_id))
        linked = self._linked_ids(row.ticket_id)
        questions = [
            {
                "id": q.id,
                "text": q.text,
                "state": q.state.value,
                "scope": q.scope,
                "field": q.field,
            }
            for q in self._research.list_questions(row.project_id)
            if q.id in linked.get(RecordKind.QUESTION, set())
        ]
        decisions = [
            {
                "id": d.id,
                "text": d.text,
                "reason": d.reason,
                "decided_on": d.decided_on.isoformat(),
                "replaced_by": d.replaced_by,
            }
            for d in self._research.list_decisions(row.project_id)
            if d.id in linked.get(RecordKind.DECISION, set())
        ]
        papers = [
            _safe_paper(paper)
            for paper in self._library.list_papers(row.project_id)
            if paper.id in linked.get(RecordKind.PAPER, set())
        ]
        claims = [
            {"id": c.id, "text": c.text, "state": c.state.value}
            for c in self._claims.list_all(row.project_id)
            if c.id in linked.get(RecordKind.CLAIM, set())
        ]
        return {
            "task_id": row.id,
            "questions": questions,
            "decisions": decisions,
            "papers": papers,
            "claims": claims,
        }

    def get_paper(self, task_id: str, paper_id: str) -> dict[str, object]:
        """Return public metadata for a paper linked to this task's ticket."""
        row = self._research_task(self._agents.visible_task(task_id))
        linked = self._linked_ids(row.ticket_id)
        if paper_id not in linked.get(RecordKind.PAPER, set()):
            raise AgentForbidden("This paper is not linked to the task's ticket.")
        paper = self._library.find_paper(paper_id)
        return _safe_paper(paper)

    def suggest(
        self,
        task_id: str,
        attempt_id: str,
        kind: SuggestionKind,
        text: str,
        *,
        reason: str = "",
        sources: Sequence[str] = (),
    ) -> Suggestion:
        """Save a new pending suggestion without modifying any research record."""
        self._research_task(self._agents.visible_task(task_id))
        row = self._agents.hold_task(task_id, attempt_id)
        cleaned_text = text.strip()
        if not cleaned_text:
            raise InputInvalid("Suggestion text must not be empty.")
        if len(cleaned_text) > MAX_TEXT_LENGTH:
            raise InputInvalid(f"Suggestion text must be at most {MAX_TEXT_LENGTH} characters.")
        cleaned_reason = reason.strip()
        if len(cleaned_reason) > MAX_TEXT_LENGTH:
            raise InputInvalid(f"Suggestion reason must be at most {MAX_TEXT_LENGTH} characters.")
        if len(sources) > MAX_ITEMS or any(len(s) > MAX_TEXT_LENGTH for s in sources):
            raise InputInvalid("sources holds too many or too long entries.")
        if kind is SuggestionKind.PAPER:
            cleaned_text = _check_doi(cleaned_text)
        item = Suggestion(
            id=str(uuid4()),
            organization_id=self._person.organization_id,
            project_id=row.project_id,
            task_id=row.id,
            kind=kind,
            text=cleaned_text,
            reason=cleaned_reason,
            sources=tuple(s.strip() for s in sources if s.strip()),
            agent=row.agent_name or "",
            model=row.agent_model or "",
            state=SuggestionState.PENDING,
            refusal_reason=None,
            created_record_id=None,
            decided_by=None,
            decided_at=None,
            created_at=self._now,
        )
        self._store.add(item)
        return item

    def list_for_project(
        self, project_id: str, state: SuggestionState | None = None
    ) -> list[Suggestion]:
        """List suggestions in a project."""
        self._projects.find(project_id)
        return self._store.list_for_project(project_id, state=state)

    def list_pending(self) -> list[Suggestion]:
        """List pending suggestions for the home page, where research is still on."""
        projects = {project.id: project for project in self._projects.list_all()}
        return [
            item
            for item in self._store.list_pending()
            if item.project_id in projects and Part.RESEARCH in projects[item.project_id].parts
        ]

    def accept(
        self,
        suggestion_id: str,
        *,
        text: str | None = None,
        openalex: OpenAlex | None = None,
    ) -> Suggestion:
        """Accept a pending suggestion and create the corresponding normal record.

        Call it from a worker thread, never from the event loop: it waits for locks.
        """
        item = self._require_pending(suggestion_id)
        final_text = (text.strip() if text is not None else item.text).strip()
        if not final_text:
            raise InputInvalid("Accepted text must not be empty.")
        source_note = _source_note(item)
        if item.kind is SuggestionKind.QUESTION:
            record_id = self._research.create_question(
                item.project_id, {"text": final_text, "scope": source_note}
            ).id
        elif item.kind is SuggestionKind.DECISION:
            reason = f"{item.reason} ({source_note})" if item.reason else source_note
            record_id = self._research.create_decision(
                item.project_id, {"text": final_text, "reason": reason}
            ).id
        elif item.kind is SuggestionKind.CLAIM:
            record_id = self._claims.create(
                item.project_id, {"text": final_text}, suggested_by=_agent_label(item)
            ).id
        else:
            if openalex is None:
                raise InputInvalid("Paper lookup service is unavailable right now.")
            paper = from_thread.run(
                partial(
                    self._library.add_paper,
                    item.project_id,
                    {"doi": _check_doi(final_text)},
                    openalex,
                    suggested_by=_agent_label(item),
                )
            )
            record_id = paper.id

        self._store.mark_decided(
            item.id,
            text=final_text,
            state=SuggestionState.ACCEPTED,
            created_record_id=record_id,
            decided_by=self._person.id,
            decided_at=self._now,
        )
        updated = self._store.find(item.id)
        assert updated is not None  # noqa: S101
        return updated

    def refuse(self, suggestion_id: str, reason: str) -> Suggestion:
        """Refuse a pending suggestion with a reason."""
        item = self._require_pending(suggestion_id)
        cleaned = reason.strip()
        if not cleaned:
            raise InputInvalid("Provide a reason when refusing a suggestion.")
        self._store.mark_decided(
            item.id,
            state=SuggestionState.REFUSED,
            refusal_reason=cleaned,
            decided_by=self._person.id,
            decided_at=self._now,
        )
        updated = self._store.find(item.id)
        assert updated is not None  # noqa: S101
        return updated

    def _require_pending(self, suggestion_id: str) -> Suggestion:
        item = self._store.find(suggestion_id, lock=True)
        if item is None:
            raise SuggestionNotFound(
                "There is no such suggestion. It may be in another organization."
            )
        if item.state is not SuggestionState.PENDING:
            raise SuggestionAlreadyDecided(
                f"This suggestion is already '{item.state.value}' and cannot be changed."
            )
        return item

    def _research_task(self, row: AgentTaskRow) -> AgentTaskRow:
        project = self._projects.find(row.project_id)
        project.require_part(Part.RESEARCH)
        return row

    def _linked_ids(self, ticket_id: str) -> dict[RecordKind, set[str]]:
        groups = self._links.groups_for(RecordKind.TICKET, ticket_id)
        return {group.kind: {entry.id for entry in group.items} for group in groups}


def _safe_paper(paper: ProjectPaper) -> dict[str, object]:
    """Return metadata safe for agents: no PDF path and no private notes."""
    return {
        "id": paper.id,
        "title": paper.title,
        "authors": list(paper.authors),
        "year": paper.year,
        "venue": paper.venue,
        "doi": paper.doi,
        "retracted": paper.retracted,
    }


def _check_doi(raw: str) -> str:
    cleaned = raw.strip().removeprefix("https://doi.org/").removeprefix("http://doi.org/")
    if not DOI.match(cleaned):
        raise InvalidDoi(f"'{raw}' is not a valid DOI. Use a format like 10.1000/xyz123.")
    return cleaned


def _agent_label(item: Suggestion) -> str:
    return f"{item.agent} ({item.model})" if item.agent or item.model else "an agent"


def _source_note(item: Suggestion) -> str:
    return f"Suggested by agent {_agent_label(item)}."
