# Decision records in the repository

Engineering decision records follow MADR in `docs/decisions/NNNN-title.md` and stay `proposed` until a person accepts, sends back or replaces them.

| Address | Does |
|---|---|
| `GET /api/projects/{id}/decision-records` | List all decision records in a project |
| `POST /api/decision-records/{id}/accept` | Accept `{text?, can_write?}`. Returns `copy_text` when changed words cannot be written |
| `POST /api/decision-records/{id}/send-back` | Send back with `{comment}` |
| `POST /api/decision-records/{id}/replace` | Mark an accepted record replaced and link both records to each other |

## Rules and limits

- States: `proposed`, `accepted`, `replaced` (sent back records use `refused`).
- Accepted decision records are immutable; create a replacement instead. One replacement can wait for review at a time.
- Task briefings carry the text of each accepted record.
- `POST /api/projects/{id}/decision-records/sync?repository_id=` reads the numbered files in `docs/decisions/`. New files become proposed records, a changed file adds a version, a sent back record waits for review again, and an accepted record is never overwritten: it is listed in `changed_on_github`. A file that cannot be kept is listed in `not_read`. Two repositories keep their own records.
- Known limits: sync runs only on request, another folder is not read, nothing is written to GitHub, and `can_write` is what the caller says.
- Duplicate MADR numbers in `docs/decisions/` are detected by `detect_duplicate_adr_numbers`.
- At most 5 accepted records matching a ticket or its changed files are returned for an agent task.
- Decision records can link to research decisions in both directions via `links.decisions`.

## Checks

`tests/test_decision_records.py` covers duplicate ADR numbers, read-only copy-text return, immutability, send-back, bidirectional replacement, the 5-record cap, engineering projects, and organization isolation.
