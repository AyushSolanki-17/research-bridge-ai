# Script keys

A person can create, list, and cancel script keys so training scripts can send runs to one project without a password.

## How it works

The server keeps script keys in [script_keys/](../../src/research_bridge_server/script_keys/).

- [models.py](../../src/research_bridge_server/script_keys/models.py) generates keys (`rb_` plus 32 random URL-safe bytes), hashes them with SHA-256, defines the limits (600 requests/minute, 5 MB/request, 2 million events/run), and provides `KeyRateLimiter`.
- [repository.py](../../src/research_bridge_server/script_keys/repository.py) stores only the SHA-256 hash and `last_four` in `script_key`, scoped to one organization for management.
- [service.py](../../src/research_bridge_server/script_keys/service.py) creates keys (defaulting `ends_on` to 90 days ahead), cancels them, and verifies incoming Bearer tokens while updating `last_used_at` and `last_used_from`.
- [router.py](../../src/research_bridge_server/script_keys/router.py) exposes:
  - `GET /api/projects/{project_id}/script-keys`
  - `POST /api/projects/{project_id}/script-keys` (returns `secret` once)
  - `DELETE /api/script-keys/{key_id}`
- [middleware.py](../../src/research_bridge_server/core/http/middleware.py) rejects any `Authorization: Bearer` request on routes other than `POST /api/otlp/v1/logs` (and `/mcp`, which checks [agent tokens](connect-an-agent.md) itself) with `403`, and [body_limit.py](../../src/research_bridge_server/core/http/body_limit.py) rejects requests over 5 MB with `413`, also when they hide their length.

## Rules and limits

- Only the SHA-256 hash is stored; the raw key is returned once on creation and never logged.
- A script key works only on `POST /api/otlp/v1/logs` and only for the project that owns it. Every other route answers `403`, and `/mcp` answers `401`.
- Default expiration is 90 days; the person can pick another date on or after today.
- Cancelled or expired keys are refused immediately.
- Limits per key: 600 requests per minute (`429`), 5 MB per request (`413`), and 2 million events per run (`429`/`413`).
- In personal mode, requests from this computer do not need a key, while the same size, rate, and event limits still apply.
- Another organization gets `404` when listing or cancelling keys.

## Checks

Covered by [tests/test_script_keys.py](../../tests/test_script_keys.py): creating/listing/cancelling keys, SHA-256-only storage, refusal on other routes (`403`), expired and cancelled keys, rate and size limits, log redaction, and isolation between organizations.
