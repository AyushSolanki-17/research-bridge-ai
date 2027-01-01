# Artifacts with versions

People and agents store reports, specs, diagrams, guides and links in one place with version history and links back to tickets, runs, claims and decisions.

| Address | Does |
|---|---|
| `GET`, `POST /api/projects/{id}/artifacts` | List artifacts (optional `?kind=`), or create one |
| `GET`, `PATCH /api/artifacts/{id}` | Show with versions, links and `may_be_outdated`, or update metadata |
| `POST /api/artifacts/{id}/versions` | Save a new version |
| `GET /api/artifacts/{id}/versions/{number}/content` | Download one version's content. Always an attachment, so a page never opens with the person's session |
| `POST /api/artifacts/{id}/accept`, `/refuse` | Accept or refuse a proposed artifact |
| `POST /api/artifacts/{id}/versions/{number}/view` | Return a 5-minute sandboxed view address (or download-only in server mode without `ARTIFACTS_URL`) |
| `GET /view/{token}` | Serve one version under strict sandbox CSP headers with no app cookies |

Known problem: a page that runs scripts can still open a WebRTC connection, which no policy in current Chrome blocks. It can send what is on the page, and it can read nothing of yours.

A HTML or SVG page is put inside a second sandboxed frame, so it cannot send itself to another site. In server mode `ARTIFACTS_URL` must have another host name than `PUBLIC_URL`. In personal mode the page is served from the app's own address and the sandbox keeps it apart. A screen that frames a view address must not allow other sites in its own `frame-src`.

## How it works

1. [`files/store.py`](../../src/research_bridge_server/files/store.py) stores uploaded content under `FILES_DIR/<sha256[:2]>/<sha256>` up to 20 MB. `make backup` saves the folder beside the database backup and `make restore` puts it back ([`files_backup.py`](../../src/research_bridge_server/database/files_backup.py)). The Docker server keeps it in `~/.research-bridge/files` on the computer.
2. [`files/secrets_scan.py`](../../src/research_bridge_server/files/secrets_scan.py) scans text before saving and refuses with the line number and kind of secret, never the value.
3. [`artifacts/tools.py`](../../src/research_bridge_server/artifacts/tools.py) provides `list_artifacts`, `read_artifact` and `save_artifact` MCP tools. Agents can read only artifacts linked to their task's ticket, and everything they save starts as `proposed`.

## Rules and limits

- Kinds: `decision_record`, `spec`, `report`, `diagram`, `guide`, `other`.
- Locations (`lives_in`): `here` (content-addressed on disk), `github` (path + `last_seen_commit`), or `link` (name + address, never fetched).
- Maximum file size is 20 MB. Executable extensions and disallowed media types are refused.
- Linked tickets, runs, claims and decisions must exist in the same project. A name has at most 200 characters.
- Files of a run are not kept in `FILES_DIR` yet, and nothing reads changed files or the last seen commit from GitHub, so `may_be_outdated` stays false.
- Accepted decision records cannot be edited directly; create a replacement instead.
- A guide reports `may_be_outdated: true` when changed files overlap `described_paths` without changing the guide itself.

## Checks

`tests/test_artifacts.py` covers version history, secret scanning, 20 MB limit and one byte over, disallowed file types, guide staleness, MCP ticket isolation, backup/restore of `FILES_DIR`, and organization isolation.
