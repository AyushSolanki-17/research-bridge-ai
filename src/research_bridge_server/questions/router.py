"""The web addresses of research questions."""

from fastapi import APIRouter

from research_bridge_server.questions.dependencies import Questions
from research_bridge_server.questions.schemas import (
    CreateQuestionRequest,
    QuestionResponse,
    UpdateQuestionRequest,
)

router = APIRouter(prefix="/api", tags=["questions"])


@router.get("/projects/{project_id}/questions")
def list_questions(project_id: str, questions: Questions) -> list[QuestionResponse]:
    """Every research question of a project, newest first."""
    return [QuestionResponse.of(item) for item in questions.list_all(project_id)]


@router.post("/projects/{project_id}/questions", status_code=201)
def create_question(
    project_id: str, new: CreateQuestionRequest, questions: Questions
) -> QuestionResponse:
    """Add a research question to a project."""
    return QuestionResponse.of(questions.create(project_id, new))


@router.get("/questions/{question_id}")
def show_question(question_id: str, questions: Questions) -> QuestionResponse:
    """One research question."""
    return QuestionResponse.of(questions.find(question_id))


@router.patch("/questions/{question_id}")
def change_question(
    question_id: str, changes: UpdateQuestionRequest, questions: Questions
) -> QuestionResponse:
    """Change only the fields that are sent."""
    return QuestionResponse.of(questions.change(question_id, changes))
