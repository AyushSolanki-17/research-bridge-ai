# Home page

A person sees at once what needs a decision, what is blocked, what is due and what changed last, across all projects.

`GET /api/home` reads only active projects. It answers with four lists: `needs_decision`, `blocked`, `due` and `recent`.

Each item has a `kind`, its `project`, a `title`, a `text` to show, a `date` and a `ticket_id`. It opens that ticket, or the project when `ticket_id` is null. Later features add other kinds, so the web app shows `text` and never makes its own.

| List | Holds | Order |
|---|---|---|
| `needs_decision` | Tickets in Review | Longest in Review first |
| `blocked` | Tickets with a block note. Waiting for another ticket is not blocked | Longest blocked first |
| `due` | Unfinished milestones that are overdue or due within 14 days | Overdue first |
| `recent` | The last 20 ticket changes, without new places in a column | Newest first |

## How it works

[`service.py`](../../src/research_bridge_server/work_summary/service.py) asks the services of `projects` and `tickets`. This area has no tables.

## Rules and limits

- Tickets of a part that is turned off are left out of every list. Milestones belong to the project and always count.
- A ticket that is in Review and blocked is in both lists.
- "Today" follows the clock and time zone of the computer that runs the server.
- Milestones without a date are not due. Only `recent` has a limit.

## Checks

`tests/test_home.py` covers each list, a hidden part and another organization. By hand: move a ticket to Review and find it here.
