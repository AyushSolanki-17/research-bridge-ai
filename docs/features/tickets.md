# Tickets and sprints

A person plans work as tickets, groups them in sprints, and moves each ticket one step at a time: To do, In progress, Review, Done.

| Address | Does |
|---|---|
| `GET`, `POST /api/projects/{id}/tickets` | List, with the filters `side`, `state`, `sprint` and `can_start`, or add |
| `GET`, `PATCH /api/tickets/{id}` | Show with its history, which names who did each change (`You` in personal mode), or change fields |
| `POST /api/tickets/{id}/move` | `{to, before, version}`: one step, or another place in the column |
| `POST`, `DELETE /api/tickets/{id}/block` | Say why it cannot go on, or let it go on |
| `GET`, `POST /api/projects/{id}/sprints` | List in order, or add (with optional `start_date` and `end_date`) |
| `GET`, `PATCH /api/sprints/{id}` | Show, or change the title, goal, dates or order |
| `POST /api/sprints/{id}/start` | Start a planned sprint and fix its pull-request parts |
| `POST /api/sprints/{id}/finish` | `{move_unfinished_to}`: finish a sprint and move unfinished tickets to another sprint or `backlog` |
| `GET /api/projects/{id}/timeline` | Dated sprints, milestones and paper deadlines in order of date |

## How it works

1. [`service.py`](../../src/research_bridge_server/tickets/service.py) and [`service.py`](../../src/research_bridge_server/sprints/service.py) lock the project before a change. So changes to one project happen one after the other.
2. [`models.py`](../../src/research_bridge_server/tickets/models.py) has the rules about one ticket, such as its steps.
3. [`graph.py`](../../src/research_bridge_server/tickets/graph.py) reads all tickets of the project and has the rules between them: what is hidden, what can start, circles, and the state of each sprint.
4. [`repository.py`](../../src/research_bridge_server/change_history/repository.py) saves each change as a line.

## Rules for tickets

- A ticket moves one step forward or back. It starts only when it is not blocked, has at least one check, and every ticket it needs is Done.
- Work that has started keeps at least one check. A Done ticket cannot be blocked, and a blocked one cannot be marked Done.
- Every change to a ticket names the `version` that the person saw. An older one gets 409, so no change is lost.
- Numbers start at 1 in each project and are never used twice. Tickets cannot be deleted.
- Needs, parents and sprints are in the same project. Subtasks have one level.
- A ticket can join one [epic](epics.md) (`epic_id`) of its project.
- Circles are refused, between tickets and also between sprints.
- `reason` may stay empty. It never stops work.
- History is never edited. PostgreSQL refuses it. A ticket shows its newest 200 lines.

## Rules for sprints

| Status | When |
|---|---|
| `done` | It has tickets, and all are Done |
| `started` | A ticket has left To do |
| `waiting` | A ticket needs an unfinished ticket outside the sprint. `waiting_for` names it or its sprint |
| `ready` | Otherwise, also when it is empty |

Nobody sets the status. It is worked out each time, so finishing one sprint frees the next. `column` is the time step for the diagram. A waiting sprint can still have a ticket that can start.

### Sprint lifecycle and parts

- A sprint has a `plan_state` of `planned`, `active` or `finished`, with optional `start_date` and `end_date` (`end_date` cannot be before `start_date`).
- Several sprints can be `active` at once. An agent that takes a ticket in a `planned` sprint starts it automatically.
- Each sprint reports `counts` for `todo`, `in_progress`, `review` and `done`.
- When a sprint starts, its pull-request `parts` are fixed. Up to 8 tickets form 1 part. Above 8 tickets, they split into nearly equal parts of at most 8 (e.g. 9 -> 5, 4; 17 -> 6, 6, 5).
- Finishing a sprint requires `move_unfinished_to` (another sprint ID in the same project, or `"backlog"`). Unfinished tickets move there; Done tickets stay in the finished sprint. A finished sprint cannot be the destination. Finishing is refused with 409 while an agent actively works on a ticket in that sprint.
- `GET /api/projects/{id}/timeline` returns dated sprints, milestones and paper deadlines ordered by date.

## A part that is turned off

Its tickets are hidden and refuse changes with 409. Nothing waits for them, because engineering must work without research. Links to them are kept and return with the part. This area imports only `projects` and shared basics. A test checks that.

## Limits

- 200 characters for a title and each check, 20,000 for a description, 5,000 for a reason or note, 50 checks and 100 needs.
- A list has no pages. It was tried with 200 tickets.

## Checks

`tests/test_tickets.py` covers every pair of steps, each refusal, changes at once, places, filters, history, hidden parts and another organization. `tests/test_sprints.py` covers sprints.
