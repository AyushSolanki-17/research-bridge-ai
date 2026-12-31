"""The web addresses of research questions."""

from fastapi import APIRouter
from pydantic import BaseModel

from research_bridge_server.questions.dependencies import Questions
from research_bridge_server.questions.models import Question, QuestionState
from research_bridge_server.questions.schemas import NewQuestion, QuestionChanges

router = APIRouter(prefix="/api", tags=["questions"])


class QuestionAnswer(BaseModel):
    """A research question as the web app shows it."""

    id: str
    text: str
    state: QuestionState
    scope: str
    field: str
    expected_output: str
    assumptions: str
    answer: str | None
    dropped_because: str | None
    version: int

    @classmethod
    def of(cls, question: Question) -> "QuestionAnswer":
        """Build the answer for a research question."""
        return cls(
            id=question.id,
            text=question.text,
            state=question.state,
            scope=question.scope,
            field=question.field,
            expected_output=question.expected_output,
            assumptions=question.assumptions,
            answer=question.answer,
            dropped_because=question.dropped_because,
            version=question.version,
        )


@router.get("/projects/{project_id}/questions")
def list_questions(project_id: str, questions: Questions) -> list[QuestionAnswer]:
    """Every research question of a project, newest first."""
    return [QuestionAnswer.of(item) for item in questions.list_all(project_id)]


@router.post("/projects/{project_id}/questions", status_code=201)
def create_question(project_id: str, new: NewQuestion, questions: Questions) -> QuestionAnswer:
    """Add a research question to a project."""
    return QuestionAnswer.of(questions.create(project_id, new))


@router.get("/questions/{question_id}")
def show_question(question_id: str, questions: Questions) -> QuestionAnswer:
    """One research question."""
    return QuestionAnswer.of(questions.find(question_id))


@router.patch("/questions/{question_id}")
def change_question(
    question_id: str, changes: QuestionChanges, questions: Questions
) -> QuestionAnswer:
    """Change only the fields that are sent."""
    return QuestionAnswer.of(questions.change(question_id, changes))
