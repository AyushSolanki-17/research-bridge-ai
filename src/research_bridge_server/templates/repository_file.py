"""A template kept in the repository: the file there is the original."""

from research_bridge_server.github.service import GitHubService
from research_bridge_server.templates.models import FOLDER, Template
from research_bridge_server.templates.service import TemplateService


def refresh_from_repository(
    templates: TemplateService, github: GitHubService, template: Template
) -> Template:
    """Return the template as its file says now, or as last saved if it cannot be read."""
    if not template.lives_in.startswith(FOLDER):
        return template
    text = github.read_repository_file(template.project_id, template.lives_in)
    if text is None or not text.strip() or text == template.text:
        return template
    return templates.update_template(template.id, {"text": text})
