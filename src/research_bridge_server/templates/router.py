"""Web routes for templates and guidelines."""

import os

from fastapi import APIRouter, Request, Response, status

from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.github.contents_client import HttpContentsClient
from research_bridge_server.github.dependencies import GitHub
from research_bridge_server.github.secrets import decrypt_token
from research_bridge_server.templates.dependencies import Templates
from research_bridge_server.templates.schemas import (
    CreateGuidelineRequest,
    CreateTemplateRequest,
    GuidelineResponse,
    TemplateResponse,
    UpdateGuidelineRequest,
    UpdateTemplateRequest,
)

router = APIRouter(prefix="/api", tags=["templates"])


@router.get("/projects/{project_id}/templates")
def list_templates(
    project_id: str, templates: Templates, kind: str | None = None
) -> list[TemplateResponse]:
    """List templates in a project (seeds 6 defaults on first read)."""
    return [TemplateResponse.of(item) for item in templates.list_templates(project_id, kind=kind)]


@router.post("/projects/{project_id}/templates", status_code=status.HTTP_201_CREATED)
def create_template(
    project_id: str, new: CreateTemplateRequest, templates: Templates
) -> TemplateResponse:
    """Create a new template."""
    return TemplateResponse.of(templates.create_template(project_id, new))


@router.get("/templates/{template_id}")
def show_template(template_id: str, templates: Templates) -> TemplateResponse:
    """Show one template."""
    return TemplateResponse.of(templates.get_template(template_id))


@router.patch("/templates/{template_id}")
def update_template(
    template_id: str, changes: UpdateTemplateRequest, templates: Templates
) -> TemplateResponse:
    """Update a template."""
    return TemplateResponse.of(templates.update_template(template_id, changes))


@router.delete("/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(template_id: str, templates: Templates) -> Response:
    """Delete a template."""
    templates.delete_template(template_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/templates/{template_id}/sync")
def sync_template_from_repo(
    template_id: str,
    request: Request,
    templates: Templates,
    github: GitHub,
    repository_id: str,
) -> TemplateResponse:
    """Read a template stored in docs/templates/ from GitHub and update it if changed."""
    tpl = templates.get_template(template_id)
    if not tpl.lives_in.startswith("docs/templates/"):
        raise InvalidInputError("Only templates with lives_in under docs/templates/ can sync.")
    repo = github.get_repository(tpl.project_id, repository_id)
    secrets_key: str = getattr(request.app.state, "secrets_key", None) or os.environ.get(
        "SECRETS_KEY", ""
    )
    token = decrypt_token(repo.encrypted_token, secrets_key)
    client = getattr(request.app.state, "contents_client", None) or HttpContentsClient()
    fetched = client.read_file(repo.owner, repo.name, tpl.lives_in, token=token)
    updated = templates.update_template(template_id, {"text": fetched.content})
    return TemplateResponse.of(updated)


@router.get("/projects/{project_id}/guidelines")
def list_guidelines(
    project_id: str, templates: Templates, given_when: str | None = None
) -> list[GuidelineResponse]:
    """List guidelines in a project."""
    return [
        GuidelineResponse.of(item)
        for item in templates.list_guidelines(project_id, given_when=given_when)
    ]


@router.post("/projects/{project_id}/guidelines", status_code=status.HTTP_201_CREATED)
def create_guideline(
    project_id: str, new: CreateGuidelineRequest, templates: Templates
) -> GuidelineResponse:
    """Create a guideline."""
    return GuidelineResponse.of(templates.create_guideline(project_id, new))


@router.get("/guidelines/{guideline_id}")
def show_guideline(guideline_id: str, templates: Templates) -> GuidelineResponse:
    """Show one guideline."""
    return GuidelineResponse.of(templates.get_guideline(guideline_id))


@router.patch("/guidelines/{guideline_id}")
def update_guideline(
    guideline_id: str, changes: UpdateGuidelineRequest, templates: Templates
) -> GuidelineResponse:
    """Update a guideline."""
    return GuidelineResponse.of(templates.update_guideline(guideline_id, changes))


@router.delete("/guidelines/{guideline_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_guideline(guideline_id: str, templates: Templates) -> Response:
    """Delete a guideline."""
    templates.delete_guideline(guideline_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
