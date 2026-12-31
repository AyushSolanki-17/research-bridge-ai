# Approve or send back

Only a person can move a ticket to Done or send an agent's work back into the queue with a
comment that the next agent reads first.

## How it works

- `POST /api/tickets/{id}/review` accepts `{decision, comment, version}`:
  - `approve` moves the ticket to `done` and marks the task `approved`.
  - `send_back` requires a comment, closes the attempt as `sent_back`, moves the ticket back to
    `in_progress`, and puts the task back in `queued`.
  - Failed or missing checks and open unanswered agent questions are returned in `warnings` and
    do not block the person.
- `GET /api/tickets/{id}/comments` and `POST /api/tickets/{id}/comments` list (newest first) and
  add person comments stored in `ticket_comments`.
- `read_task` returns `latest_comment` (newest first), earlier `comments`, `answers`, and
  `reports` from previous attempts.
- `GET /api/home/decisions` returns everything waiting for the person (reviews, open agent
  questions, pending suggestions, flagged claims that are not withdrawn, and runs without news),
  ordered oldest first. A claim is dated by when it was made.

## Rules and limits

- **Known limit (personal mode):** in personal mode there is no sign-in, so any program running on
  this computer could call `POST /api/tickets/{id}/review`. Use server mode when untrusted
  programs or people share access.
- Agents have no MCP tool to call `review` or mark a ticket Done.
- A stale `version` is refused with HTTP 409, and so is a decision on a ticket that is not in
  Review.
- A warning also names a run of the latest attempt that is marked not valid.
- A question of an attempt that was given back or taken back is no longer listed.

## Checks

Covered by [`tests/test_agent_review.py`](../../tests/test_agent_review.py).
