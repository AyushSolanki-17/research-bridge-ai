# Templates and guidelines

Projects start with six Markdown templates and let people define short guidelines (capped at 300 words together for agents) so reports and records follow one consistent form.

| Address | Does |
|---|---|
| `GET`, `POST /api/projects/{id}/templates` | List (seeds 6 defaults), or create |
| `GET`, `PATCH`, `DELETE /api/templates/{id}` | Show, update, or delete |
| `GET`, `POST /api/projects/{id}/guidelines` | List, or create |
| `GET`, `PATCH`, `DELETE /api/guidelines/{id}` | Show, update, or delete |

## Rules and limits

- Six default templates: decision record, spec, handover, run report, bug report, review notes.
- MCP tools: `get_template` and `get_guidelines` (capped at 300 words together, reporting `truncated: true` if any guideline was omitted).
- The six are added once per project, so a deleted one stays deleted. With two templates of one kind the newest is used.
- Templates living in the repository store their `docs/templates/...` path in `lives_in`. `get_template` reads the file from the first connected repository that has it, and `POST /api/templates/{id}/sync?repository_id=` does it on request. If GitHub cannot be read, the last saved text is given. `must_have` is not taken from the file.
- When an artifact is saved, its Markdown headings are compared against the template's `must_have` list and missing headings are returned in `missing_parts` without modifying the content.

The MCP tools `get_template` and `get_guidelines` refuse a project that the agent's token does not allow.

## Checks

`tests/test_templates.py` covers the 6 defaults, missing headings on artifact save, the 300-word guideline budget, CRUD, and organization isolation.
