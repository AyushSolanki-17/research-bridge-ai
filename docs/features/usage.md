# Time, tokens and cost

Records optional minutes, input/output tokens and cost for each ticket and summarizes them per ticket, agent or model without hiding missing values.

| Address | Does |
|---|---|
| `GET /api/tickets/{id}/usage` | Summary and reported entries for one ticket |
| `POST /api/tickets/{id}/usage` | Record an optional usage report for a ticket |
| `GET /api/projects/{id}/usage?from=&to=&by=ticket\|agent\|model` | Project summary grouped by ticket, agent or model |

## Rules and limits

- All numbers are optional; missing values remain `None` and are never treated as zero.
- When any report is missing a number or has unknown billing, `is_complete` is `false` and `label` is `"at least"`.
- Costs are summed separately per currency (`costs_by_currency`). A currency is a code of three letters.
- A date in `to` includes that whole day (UTC).
- An agent sends `usage` with `report_result`. An unknown key or a value of the wrong type is refused, never dropped.
- Subscription usage (`billing_kind="subscription"`) is kept separate from `own_key` cost and is never converted into money.

## Checks

`tests/test_usage.py` covers missing parts (`at least`), two currencies, subscription separation, two agents on one ticket, grouping by ticket/agent/model, and organization isolation.
