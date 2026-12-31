"""What an agent may read about the research behind its task."""

from collections.abc import Mapping

from research_bridge_server.agent_tasks.access import TaskAccess
from research_bridge_server.agent_tasks.exceptions import AgentForbidden
from research_bridge_server.agent_tasks.models import AgentTaskRow
from research_bridge_server.claims.models import Claim
from research_bridge_server.decisions.models import Decision
from research_bridge_server.project_papers.models import ProjectPaper
from research_bridge_server.projects.models import Part
from research_bridge_server.questions.models import Question
from research_bridge_server.suggestions.research_areas import ResearchAreas
from research_bridge_server.traceability.models import RecordKind

_NOTHING: frozenset[str] = frozenset()


class ResearchContext:
    """Reads only records that are linked to the ticket of a task. No PDFs, notes or runs."""

    def __init__(self, tasks: TaskAccess, research: ResearchAreas) -> None:
        self._tasks = tasks
        self._research = research

    def read(self, task_id: str) -> dict[str, object]:
        """Return the linked questions, decisions, papers and claims."""
        task = self._require_task(task_id)
        project_id = task.project_id
        linked = self._linked_ids(task.ticket_id)
        questions = linked.get(RecordKind.QUESTION, _NOTHING)
        decisions = linked.get(RecordKind.DECISION, _NOTHING)
        papers = linked.get(RecordKind.PAPER, _NOTHING)
        claims = linked.get(RecordKind.CLAIM, _NOTHING)
        areas = self._research
        return {
            "task_id": task.id,
            "questions": [
                _show_question(item)
                for item in (areas.questions.list_all(project_id) if questions else ())
                if item.id in questions
            ],
            "decisions": [
                _show_decision(item)
                for item in (areas.decisions.list_all(project_id) if decisions else ())
                if item.id in decisions
            ],
            "papers": [
                _show_paper(item)
                for item in (areas.papers.list_all(project_id) if papers else ())
                if item.id in papers
            ],
            "claims": [
                _show_claim(item)
                for item in (areas.claims.list_all(project_id) if claims else ())
                if item.id in claims
            ],
        }

    def read_paper(self, task_id: str, paper_id: str) -> dict[str, object]:
        """Return public metadata for one linked paper."""
        task = self._require_task(task_id)
        if paper_id not in self._linked_ids(task.ticket_id).get(RecordKind.PAPER, _NOTHING):
            raise AgentForbidden("This paper is not linked to the task's ticket.")
        return _show_paper(self._research.papers.find(paper_id))

    def _require_task(self, task_id: str) -> AgentTaskRow:
        task = self._tasks.require(task_id)
        self._research.projects.find(task.project_id).require_part(Part.RESEARCH)
        return task

    def _linked_ids(self, ticket_id: str) -> Mapping[RecordKind, frozenset[str]]:
        groups = self._research.links.groups_for(RecordKind.TICKET, ticket_id)
        return {group.kind: frozenset(entry.id for entry in group.items) for group in groups}


def _show_question(question: Question) -> dict[str, object]:
    return {
        "id": question.id,
        "text": question.text,
        "state": question.state.value,
        "scope": question.scope,
        "field": question.field,
    }


def _show_decision(decision: Decision) -> dict[str, object]:
    return {
        "id": decision.id,
        "text": decision.text,
        "reason": decision.reason,
        "decided_on": decision.decided_on.isoformat(),
        "replaced_by": decision.replaced_by,
    }


def _show_claim(claim: Claim) -> dict[str, object]:
    return {"id": claim.id, "text": claim.text, "state": claim.state.value}


def _show_paper(paper: ProjectPaper) -> dict[str, object]:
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
