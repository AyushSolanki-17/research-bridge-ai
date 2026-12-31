# Epics

A person can group tickets under an epic that spans multiple sprints, see the claims and decisions linked to its tickets, and turn epics off for a project without losing data.

## How it works

The server keeps epics in [epics/](../../src/research_bridge_server/epics/).

- [models.py](../../src/research_bridge_server/epics/models.py) defines `Epic`, `EpicState`, and `compute_epic_state()`.
- [repository.py](../../src/research_bridge_server/epics/repository.py) reads and writes `epics`, and gathers their tickets.
- [service.py](../../src/research_bridge_server/epics/service.py) checks `uses_epics`, numbers epics `{SHORT_NAME}-E{n}`, requires a reason when stopping, handles optimistic `version` checks, and shows the `claim`, `decision` and `artifact` records linked to the tickets as outcomes.
- [router.py](../../src/research_bridge_server/epics/router.py) exposes:
  - `GET`, `POST /api/projects/{project_id}/epics`
  - `GET`, `PATCH /api/epics/{epic_id}`
- `PATCH /api/tickets/{ticket_id}` accepts `epic_id` (a ticket has at most one epic).
- `PATCH /api/projects/{project_id}` accepts `uses_epics`.

## Rules and limits

- Every epic belongs to one organization. Another organization gets `404`.
- Numbers use the project's short name, such as `LDM-E1`.
- State is computed from tickets: `not_started`, `in_progress`, or `done`. A person may set `stopped` with a non-empty `stopped_reason`.
- `outcomes` lists linked `claim`, `decision`, and `artifact` records, leaving out kinds with no items.
- Turning `uses_epics` off hides epics from `GET /projects/{id}/epics`, keeps the data, and refuses new epics, changes to epics and changes of a ticket's epic with `409`. `GET /api/epics/{id}` answers `409` too.
- A ticket answers with its `epic_id`. Changing it raises the ticket's version and is written in its history.
- A ticket can be linked to a claim, so that the claim shows as an outcome of its epic.
- Epics work on both research and engineering projects.

## Checks

Covered by [tests/test_epics.py](../../tests/test_epics.py): ticket moving between epics, computed states and stopped state, linked outcomes, turning epics off, engineering project, and isolation between organizations.
