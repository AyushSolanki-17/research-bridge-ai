# Projects

A person creates a project for engineering, research or both, with a goal, milestones and a next deadline.

| Address | Does |
|---|---|
| `GET`, `POST /api/projects` | List by name (`?state=active\|archived\|deleted`), or add |
| `GET`, `PATCH /api/projects/{id}` | Show, or change the name, goal, kind or `uses_epics` |
| `POST /api/projects/{id}/archive`, `/unarchive` | Archive (read-only, hidden from default list) or unarchive |
| `DELETE /api/projects/{id}` | Soft-delete for 30 days after confirming `{short_name}` |
| `POST /api/projects/{id}/restore` | Restore a deleted project within 30 days |
| `POST /api/projects/{id}/milestones` | Add a milestone |
| `PATCH`, `DELETE /api/projects/{id}/milestones/{id}` | Change, finish (`done`), or remove one |

A change to a milestone answers with the whole project, because its next deadline can change too.

## How it works

1. [`router.py`](../../src/research_bridge_server/projects/router.py) checks the input with [`schemas.py`](../../src/research_bridge_server/projects/schemas.py) and calls one method of [`service.py`](../../src/research_bridge_server/projects/service.py).
2. The service locks the project, so two changes at once happen one after the other.
3. The rules are in [`models.py`](../../src/research_bridge_server/projects/models.py), and the SQL in [`repository.py`](../../src/research_bridge_server/projects/repository.py).

## Rules and limits

- `kind` is `engineering`, `research` or `both`, and can change at any time. `parts` lists what is turned on.
- `Project.require_part` is the only place that decides whether a part may get new records. It answers 409 for a part that is off. Every area calls it. Records of that part are hidden, never deleted, and return when it is turned on.
- The short name has 2 to 5 capital letters, is unique in the organization and never changes, because it starts ticket numbers such as `LAB-15`.
- A name has at most 200 characters and a goal 5,000. Both are required.
- The next deadline is the earliest unfinished milestone with a date, also when it is overdue. "Today" follows the clock and time zone of the computer that runs the server.
- Finishing a milestone twice keeps the first date.
- An archived or deleted project is hidden from default lists and the home page, and every change to its records answers 409. It can still be read. `ProjectService.lock`, which every area calls before a change, enforces this.
- Deleting a project requires typing its short name again (`409` if wrong). It can be restored for 30 days.
- [`purge.py`](../../src/research_bridge_server/projects/purge.py) permanently removes projects deleted at least 30 days ago on server startup and once a day, logging only the project ID (never its name). Every table with `project_id` is listed in `PROJECT_TABLES` and checked by a test.
- Deleting a milestone cannot be undone.

## Checks

`tests/test_projects.py` covers the kind in both directions, limits, deadlines, milestones and another organization. `tests/test_record_rules.py` covers changes to a closed project. `tests/test_project_lifecycle.py` covers archive, unarchive, delete confirmation, day 29/31 restore and purge, the `PROJECT_TABLES` completeness check, and another organization.
