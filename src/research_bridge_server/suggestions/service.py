"""What agents can suggest, and what a person does with it."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from functools import partial
from uuid import uuid4

from anyio import from_thread

from research_bridge_server.agent_tasks.access import TaskAccess
from research_bridge_server.agent_tasks.models import MAX_ITEMS, MAX_TEXT_LENGTH
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.core.identity import Person
from research_bridge_server.paper_search.openalex_client import DOI, OpenAlex
from research_bridge_server.project_papers.exceptions import InvalidDoi
from research_bridge_server.projects.models import Part
from research_bridge_server.suggestions.exceptions import (
    SuggestionAlreadyDecided,
    SuggestionNotFound,
)
from research_bridge_server.suggestions.models import Suggestion, SuggestionKind, SuggestionState
from research_bridge_server.suggestions.repository import SuggestionRepository
from research_bridge_server.suggestions.research_areas import ResearchAreas


class SuggestionService:
    """Saves suggestions of agents, and creates a record when a person accepts one."""

    def __init__(
        self,
        suggestions: SuggestionRepository,
        tasks: TaskAccess,
        research: ResearchAreas,
        person: Person,
        now: datetime,
    ) -> None:
        self._store = suggestions
        self._tasks = tasks
        self._research = research
        self._projects = research.projects
        self._person = person
        self._now = now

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
        self._projects.find(self._tasks.require(task_id).project_id).require_part(Part.RESEARCH)
        row = self._tasks.hold(task_id, attempt_id)
        cleaned_text, cleaned_reason = _check_words(kind, text, reason)
        item = Suggestion(
            id=str(uuid4()),
            organization_id=self._person.organization_id,
            project_id=row.project_id,
            task_id=row.id,
            kind=kind,
            text=cleaned_text,
            reason=cleaned_reason,
            sources=_check_sources(sources),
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
        """List pending suggestions where research is still on."""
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
        final_text = (item.text if text is None else text).strip()
        if not final_text:
            raise InvalidInputError("Accepted text must not be empty.")
        if item.kind is SuggestionKind.PAPER:
            record_id = self._add_paper(item, final_text, openalex)
        else:
            record_id = self._add_record(item, final_text)
        return self._decide(
            replace(
                item,
                state=SuggestionState.ACCEPTED,
                text=final_text,
                created_record_id=record_id,
            )
        )

    def refuse(self, suggestion_id: str, reason: str) -> Suggestion:
        """Refuse a pending suggestion with a reason."""
        item = self._require_pending(suggestion_id)
        cleaned = reason.strip()
        if not cleaned:
            raise InvalidInputError("Provide a reason when refusing a suggestion.")
        return self._decide(replace(item, state=SuggestionState.REFUSED, refusal_reason=cleaned))

    def _decide(self, item: Suggestion) -> Suggestion:
        decided = replace(item, decided_by=self._person.id, decided_at=self._now)
        self._store.save_decision(decided)
        return decided

    def _add_record(self, item: Suggestion, text: str) -> str:
        source = f"Suggested by agent {_agent_label(item)}."
        research = self._research
        if item.kind is SuggestionKind.QUESTION:
            return research.questions.create(item.project_id, {"text": text, "scope": source}).id
        if item.kind is SuggestionKind.DECISION:
            reason = f"{item.reason} ({source})" if item.reason else source
            return research.decisions.create(item.project_id, {"text": text, "reason": reason}).id
        label = _agent_label(item)
        return research.claims.create(item.project_id, {"text": text}, suggested_by=label).id

    def _add_paper(self, item: Suggestion, text: str, openalex: OpenAlex | None) -> str:
        if openalex is None:
            raise InvalidInputError("Paper lookup service is unavailable right now.")
        add = partial(
            self._research.papers.add,
            item.project_id,
            {"doi": _check_doi(text)},
            openalex,
            suggested_by=_agent_label(item),
        )
        return from_thread.run(add).id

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


def _check_words(kind: SuggestionKind, text: str, reason: str) -> tuple[str, str]:
    """Return the cleaned text and reason. Raises InvalidInputError or InvalidDoi."""
    text, reason = text.strip(), reason.strip()
    if not text:
        raise InvalidInputError("Suggestion text must not be empty.")
    for name, value in (("text", text), ("reason", reason)):
        if len(value) > MAX_TEXT_LENGTH:
            raise InvalidInputError(
                f"Suggestion {name} must be at most {MAX_TEXT_LENGTH} characters."
            )
    return (_check_doi(text) if kind is SuggestionKind.PAPER else text), reason


def _check_sources(sources: Sequence[str]) -> tuple[str, ...]:
    if len(sources) > MAX_ITEMS or any(len(source) > MAX_TEXT_LENGTH for source in sources):
        raise InvalidInputError("sources holds too many or too long entries.")
    return tuple(source.strip() for source in sources if source.strip())


def _check_doi(raw: str) -> str:
    cleaned = raw.strip().removeprefix("https://doi.org/").removeprefix("http://doi.org/")
    if not DOI.match(cleaned):
        raise InvalidDoi(f"'{raw}' is not a valid DOI. Use a format like 10.1000/xyz123.")
    return cleaned


def _agent_label(item: Suggestion) -> str:
    return f"{item.agent} ({item.model})" if item.agent or item.model else "an agent"
