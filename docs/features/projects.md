# Projects

A person creates a project for engineering, research or both, with a goal, milestones and a next deadline.

| Address | Does |
|---|---|
| `GET`, `POST /api/projects` | List by name, or add |
| `GET`, `PATCH /api/projects/{id}` | Show, or change the name, goal or kind |
| `POST /api/projects/{id}/milestones` | Add a milestone |
| `PATCH`, `DELETE /api/projects/{id}/milestones/{id}` | Change, finish (`done`), or remove one |

A change to a milestone answers with the whole project, because its next deadline can change too.

## How it works

1. [`routes.py`](../../src/research_bridge/workspace/projects/routes.py) checks the input with [`inputs.py`](../../src/research_bridge/workspace/projects/inputs.py) and calls one method of [`service.py`](../../src/research_bridge/workspace/projects/service.py).
2. The service locks the project, so two changes at once happen one after the other.
3. The rules are in [`models.py`](../../src/research_bridge/workspace/projects/models.py), and the SQL in [`store.py`](../../src/research_bridge/workspace/projects/store.py).

## Rules and limits

- `kind` is `engineering`, `research` or `both`, and can change at any time. `parts` lists what is turned on.
- `Project.require_part` is the only place that decides whether a part may get new records. It answers 409 for a part that is off. Every area calls it. Records of that part are hidden, never deleted, and return when it is turned on.
- The short name has 2 to 5 capital letters, is unique in the organization and never changes, because it starts ticket numbers such as `LAB-15`.
- A name has at most 200 characters and a goal 5,000. Both are required.
- The next deadline is the earliest unfinished milestone with a date, also when it is overdue. "Today" follows the clock and time zone of the computer that runs the server.
- Finishing a milestone twice keeps the first date.
- Deleting a milestone cannot be undone. A project cannot be deleted yet.

## Checks

`tests/workspace/test_projects.py` covers the kind in both directions, limits, deadlines, milestones and another organization.
