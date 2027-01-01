# Research records

A person can record research questions, hypotheses, and decisions for a project, with reasons they can read later.

## How it works

Each kind has its own folder: [questions/](../../src/research_bridge_server/questions/), [hypotheses/](../../src/research_bridge_server/hypotheses/) and [decisions/](../../src/research_bridge_server/decisions/).

- `models.py` defines `Question`, `Hypothesis`, `Decision` and `RefusedOption`, with the state rules.
- `repository.py` reads and writes one table, scoped to one organization.
- `service.py` checks project access, the `version` and the research part before saving. Hypotheses and decisions ask `QuestionService` whether a question is in the project.
- `router.py` exposes:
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
- An answer may name what is behind it in `answer_behind`: up to 100 IDs of experiments or runs of the same project. Any other ID returns `404`. The records are not checked again if they change later.
- Hypothesis state is `untested`, `supported`, `not_supported`, or `unclear`. Only a person sets it.
- Changing a research question or hypothesis requires its current `version`. An outdated or missing version returns `409`.
- Decisions require a non-empty `reason` and keep any refused options (`{option, why}`).
- Decisions are never edited or deleted; a database trigger enforces this. `POST /api/decisions/{id}/replace` creates a new decision pointing to the old one via `replaces`, and the old one reports `replaced_by`. Replacing the same decision twice returns `409`.
- Links between records and agent suggestions are not part of this feature. See [links](links.md).

## Checks

Covered by [tests/test_research.py](../../tests/test_research.py), including missing reasons, answering or dropping without required text, version conflicts, replacing a decision twice, engineering-only projects, and isolation between organizations.
