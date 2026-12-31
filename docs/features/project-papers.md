# Project papers and notes

A person can add a paper to a project by DOI, link it to a research question, and write notes kept apart from facts fetched from OpenAlex.

## How it works

The server keeps them in [project_papers/](../../src/research_bridge_server/project_papers/).

- [models.py](../../src/research_bridge_server/project_papers/models.py) defines `ProjectPaper` and `PaperNote`.
- [repository.py](../../src/research_bridge_server/project_papers/repository.py) and [note_repository.py](../../src/research_bridge_server/project_papers/note_repository.py) read and write papers and notes, scoped to one organization.
- [service.py](../../src/research_bridge_server/project_papers/service.py) normalizes DOIs, asks OpenAlex for the facts, prevents duplicates, checks `version`, and asks before a delete whether notes, links or proofs still need the paper. [events.py](../../src/research_bridge_server/project_papers/events.py) describes these guards. [note_service.py](../../src/research_bridge_server/project_papers/note_service.py) handles notes.
- [router.py](../../src/research_bridge_server/project_papers/router.py) exposes:
  - `GET`, `POST /api/projects/{project_id}/papers`
  - `GET`, `PATCH`, `DELETE /api/project-papers/{paper_id}`
  - `GET`, `POST /api/project-papers/{paper_id}/notes`
  - `PATCH`, `DELETE /api/notes/{note_id}`

Lists return newest first.

## Rules and limits

- Every paper and note belongs to one organization. Another organization gets `404`.
- Engineering-only projects refuse new or changed papers and notes with `409`. Existing records remain readable.
- Adding a paper looks up the DOI in OpenAlex. If OpenAlex fails (`404`, `429`, `502`), nothing is saved.
- Adding the same DOI twice in one project returns `409`.
- The project is not locked while OpenAlex answers, because a second request waiting for that lock would stop the server. It is locked and checked again before saving.
- Missing values stay `null`. An unknown licence is `null`, never `"free"`.
- Notes are stored in a separate table from OpenAlex facts.
- Deleting a paper that has notes returns `409` with the number of notes, unless `?with_notes=true` is passed.
- Changing a paper or note requires its current `version`. An outdated or missing version returns `409`.
- PDF upload, Zotero import, and tags are not part of this feature.

## Checks

Covered by [tests/test_library.py](../../tests/test_library.py) using a fake OpenAlex client: found, unknown, rate-limited, down, added twice, missing values/licence, linking to a research question, notes that block delete unless `?with_notes=true`, engineering-only projects, and isolation between organizations.
