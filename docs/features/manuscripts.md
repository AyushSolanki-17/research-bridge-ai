# Paper plans

A person can plan a paper with sections, co-authors, a target venue, a milestone deadline, and readiness counts showing what is left before sending.

## How it works

The server keeps paper plans in [manuscripts/](../../src/research_bridge_server/manuscripts/).

- [models.py](../../src/research_bridge_server/manuscripts/models.py) defines `Manuscript`, `ManuscriptSection`, `ManuscriptAuthor`, `CheckCount`, `ManuscriptState`, and `SectionState`.
- [repository.py](../../src/research_bridge_server/manuscripts/repository.py), `section_repository.py` and `author_repository.py` read and write manuscripts, sections with their claims, and authors.
- [service.py](../../src/research_bridge_server/manuscripts/service.py), `section_service.py` and `author_service.py` change them. [deadlines.py](../../src/research_bridge_server/manuscripts/deadlines.py) keeps the deadline as a project milestone, so it shows as due. A claim can sit in several sections. `to_check` counts have a fixed order. Author names are never logged.
- [router.py](../../src/research_bridge_server/manuscripts/router.py) exposes:
  - `GET`, `POST /api/projects/{project_id}/manuscripts`
  - `GET`, `PATCH /api/manuscripts/{manuscript_id}`
  - `POST /api/manuscripts/{manuscript_id}/sections`
  - `PATCH`, `DELETE /api/manuscripts/{manuscript_id}/sections/{section_id}`
  - `POST /api/manuscripts/{manuscript_id}/authors`
  - `PATCH`, `DELETE /api/manuscripts/{manuscript_id}/authors/{author_id}`

## Rules and limits

- Every manuscript belongs to one organization. Another organization gets `404`.
- Engineering-only projects refuse new or changed manuscripts with `409`.
- Manuscript states are `writing`, `sent`, `accepted`, and `rejected`. Section states are `not_started`, `draft`, and `ready`.
- `to_check` returns counts (never a single percentage) in this order: `flagged_claims`, `claims_without_proof`, `claims_in_no_section`, `claims_on_one_run`.
- A section takes only claims of its own project (`404` otherwise). A section with links cannot be deleted before them (`409`).
- A plan that is `sent`, `accepted` or `rejected` marks its deadline milestone done, so it leaves the home page. Going back to `writing` opens it again.
- Changing the title of a plan does not rename its milestone.
- Deadlines are stored as project milestones so they show up on the home page.
- Authors store only `name`, `order`, and `role`. Author names are never logged.

## Checks

Covered by [tests/test_manuscripts.py](../../tests/test_manuscripts.py): a claim placed in two sections, each reason in `to_check`, deadline appearing on the home page, authors without names in logs, engineering-only projects, and isolation between organizations.
