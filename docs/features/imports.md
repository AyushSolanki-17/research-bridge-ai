# Import a backlog and GitHub Issues

Import existing plans from Markdown ticket tables or CSV with a preview step before saving anything atomically.

| Address | Does |
|---|---|
| `POST /api/projects/{id}/imports/preview` | Parse and classify `new`, `changed`, `already_here`, `possible_duplicates`, and `problems` with line numbers |
| `POST /api/imports/{id}/confirm` | Save a pending preview all-or-nothing (`overwrite_changed` defaults to `false`) |

## Supported columns

| Column | Required | Notes |
|---|---|---|
| `ID` / `Key` / `Number` | Recommended | Source identifier used to detect repeats and changes |
| `Title` / `Ticket` / `Name` | Yes | Ticket title |
| `Description` | No | Optional body |
| `Side` | No | `engineering`, `research`, or `shared` (defaults to `engineering`) |
| `Checks` / `Done when` | No | Semicolon-separated list of checks |
| `Milestone` | No | Becomes a sprint when `milestone_mode="sprint"` |

### Markdown example

```markdown
| ID | Ticket | Side | Checks | Milestone |
|---|---|---|---|---|
| EX-1 | Add login | engineering | Users can sign in | Sprint 1 |
```

### CSV example

```csv
ID,Title,Side,Checks,Milestone
EX-1,Add login,engineering,Users can sign in,Sprint 1
```

## Rules and limits

- Confirming is refused with 409 if the project's tickets changed after the preview was created, or if the preview was already confirmed.
- Source keys are stored per project, so repeating an import reports items as `already_here` with no duplicates.
- Changed items are never overwritten unless `overwrite_changed: true` is passed. Checks are replaced only when the source has checks of its own.
- A CSV field larger than 128 KB refuses the whole preview and names the line.

## Checks

`tests/test_imports.py` covers repeat imports, changed items, duplicate detection, broken rows with line numbers, stale preview refusal (409), milestone-to-sprint creation, and organization isolation.
