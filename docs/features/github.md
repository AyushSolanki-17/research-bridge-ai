# GitHub repositories and pull requests

A person connects GitHub repositories to a project, links pull requests to tickets, and sees each pull request's merge state, checks, and commit runs.

| Address | Does |
|---|---|
| `GET`, `POST /api/projects/{id}/repositories` | List connected repositories, or add `{address, access, token?}` |
| `DELETE /api/repositories/{id}` | Remove a repository and its linked pull requests |
| `GET`, `POST /api/tickets/{id}/pull-requests` | List (auto-refreshing if older than 1 minute), or link `{url, replace?, part_number?}` |
| `POST /api/pull-requests/{id}/refresh` | Refresh state and checks from GitHub |
| `GET /api/commits/{repository_id}/{sha}` | Return the ticket, pull request and runs linked to a commit SHA |

## How it works

1. [`github_client.py`](../../src/research_bridge_server/github/github_client.py) holds all GitHub REST API calls. No other folder talks to GitHub.
2. [`secrets.py`](../../src/research_bridge_server/github/secrets.py) encrypts fine-grained GitHub tokens using a key derived from `SECRETS_KEY`. Stored tokens are never returned in API responses.
3. [`service.py`](../../src/research_bridge_server/github/service.py) enforces one pull request per `(repository, sprint, part_number)` unless `replace=true`.
4. [`commit_lookup.py`](../../src/research_bridge_server/runs/commit_lookup.py) matches commit SHAs to recorded runs.

## Rules and limits

- Recommended token: a fine-grained GitHub token scoped to chosen repositories with read-only permissions (`contents:read`, `metadata:read`, `pull_requests:read`, `issues:read`, `commit_statuses:read`, `actions:read`). Write access adds `contents:write`.
- Checks are `passed`, `failed`, `running`, or `not_known`. Missing or failed responses are never reported as `passed`. Up to 1000 check runs and 1000 commit statuses are read; with more, the state is `failed` or `not_known`.
- GitHub gives fine-grained tokens no permission to read check runs. When it refuses them, the newest run of each GitHub Actions workflow is read instead. Checks that other apps report only as check runs are then not seen, so `passed` covers Actions and commit statuses.
- When a pull request is opened and its saved state is older than one minute, it refreshes from GitHub. If GitHub fails (refused token, rate limit, or outage), the last known state is kept along with `last_error` and `age_seconds`.
- A merged pull request never moves its ticket to Done automatically.

## Checks

`tests/test_github.py` covers all check states, encrypted tokens, refused tokens, rate limits, sprint part replacement, stale refresh, deleted repositories, commit lookups with two runs, and organization isolation.
