# Research records

A person can record research questions, hypotheses, and decisions for a project, with reasons they can read later.

## How it works

The server keeps them in [research/](../../src/research_bridge_server/research/).

- [models.py](../../src/research_bridge_server/research/models.py) defines `Question`, `Hypothesis`, `Decision`, and `RefusedOption`, along with the state rules.
- [repository.py](../../src/research_bridge_server/research/repository.py) reads and writes the `questions`, `hypotheses`, and `decisions` tables, scoped to one organization.
- [service.py](../../src/research_bridge_server/research/service.py) checks project access, optimistic `version` matching, and research-part rules before saving.
- [router.py](../../src/research_bridge_server/research/router.py) exposes:
  - `GET`, `POST /api/projects/{project_id}/questions`
  - `GET`, `PATCH /api/questions/{question_id}`
  - `GET`, `POST /api/projects/{project_id}/hypotheses`
  - `PATCH /api/hypotheses/{hypothesis_id}`
  - `GET`, `POST /api/projects/{project_id}/decisions`
  - `GET /api/decisions/{decision_id}`
  - `POST /api/decisions/{decision_id}/replace`

Lists return newest first.

## Rules and limits

- Every record belongs to one organization. Another organization gets `404`.
- Engineering-only projects refuse new or changed research records with `409`. Existing records remain readable.
- Research question state is `open`, `answered` (needs a non-empty `answer`), or `dropped` (needs a non-empty `dropped_because`).
- Hypothesis state is `untested`, `supported`, `not_supported`, or `unclear`. Only a person sets it.
- Changing a research question or hypothesis requires its current `version`. An outdated or missing version returns `409`.
- Decisions require a non-empty `reason` and keep any refused options (`{option, why}`).
- Decisions are never edited or deleted; a database trigger enforces this. `POST /api/decisions/{id}/replace` creates a new decision pointing to the old one via `replaces`, and the old one reports `replaced_by`. Replacing the same decision twice returns `409`.
- Links between records and agent suggestions are not part of this feature.

## Checks

Covered by [tests/test_research.py](../../tests/test_research.py), including missing reasons, answering or dropping without required text, version conflicts, replacing a decision twice, engineering-only projects, and isolation between organizations.
