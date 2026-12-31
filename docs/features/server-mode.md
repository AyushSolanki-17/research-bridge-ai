# Server mode and reaching your server

Run Research Bridge on a shared server with passwords, invitations and two roles (`owner` and `member`), so another computer, a phone, Google Colab or Kaggle can reach it over HTTPS.

## Why `localhost` does not work from Colab or Kaggle

Colab and Kaggle notebooks run on Google's computers, not on yours. Inside a notebook, `localhost` points to that remote machine. To reach your self-hosted Research Bridge app from a notebook, phone or lab machine, the server needs an address on the internet over HTTPS.

## Before you open any tunnel or port

**Server mode must be on before anything on the internet can reach the app.** Stop a running `make start` (Ctrl+C) first. Never expose `personal` mode (`APP_MODE=personal`), because it has no sign-in.

```sh
export APP_MODE=server
export PUBLIC_URL=https://your-address.example
export DATABASE_URL=postgresql://research_bridge:local-only@127.0.0.1:5433/research_bridge
make db-server
uv run python -m research_bridge_server.database
uv run python -m research_bridge_server
```

Set `WEB_DIR` to a built web app to open it in a browser. Without it the server answers only `/api`.

On the first start the terminal prints a one-time setup code. Create the owner with it:

```sh
curl -X POST "$PUBLIC_URL/api/setup" -H 'Content-Type: application/json' \
  -d '{"name": "Your name", "email": "you@example.org", "password": "at least 12 characters", "setup_code": "the code"}'
```

The first owner gets the projects and tickets that were made in personal mode in the same database.

## Three ways to reach your server

Commands below were checked against the official documentation on 2026-12-31.

### 1. A tunnel from your own computer (simplest)

- **Cloudflare Quick Tunnel** (free, no account; a **new random address at each start**). Open it first, then start the server with the printed `https://….trycloudflare.com` address as `PUBLIC_URL`:

  ```sh
  cloudflared tunnel --url http://localhost:8000
  ```

  It is meant for testing: no uptime promise, at most 200 requests at once, and no server-sent events. Stop it with Ctrl+C.

- **Tailscale Funnel** (the address stays the same; public ports `443`, `8443` or `10000`):

  ```sh
  tailscale funnel 8000
  ```

  Stop it with Ctrl+C. With `--bg` it keeps running; `tailscale funnel reset` then turns it off.

### 2. A small rented server with Caddy for HTTPS

On the server, start the database and the app with the `server` profile of [compose.yaml](../../compose.yaml):

```sh
PUBLIC_URL=https://lab.example.org docker compose --profile server up --detach
docker compose --profile server logs server    # shows the setup code
```

Then let Caddy, on the same machine, get the certificate and pass requests on:

```caddyfile
lab.example.org {
    reverse_proxy 127.0.0.1:8000
}
```

A web app for `WEB_DIR` must be inside this folder, such as `WEB_DIR=/app/web`.

### 3. No public address at all (run file)

Run the notebook on its own and bring the results back in a file, instead of connecting. This app cannot read such a file yet.

## Check your connection

```sh
PUBLIC_URL=https://lab.example.org make check-connection
```

[`connection_check.py`](../../src/research_bridge_server/core/connection_check.py) calls `GET PUBLIC_URL/api/reachable` from outside and tells apart:

- `all_good` — server mode answered and requires sign-in.
- `personal_mode` — personal mode is exposed without sign-in. Close the tunnel and switch to `APP_MODE=server`.
- `wrong_host` — the server refused the `Host` header (403). Update `PUBLIC_URL` to match the exact address people open.
- `wrong_certificate` — TLS certificate verification failed.
- `no_answer` — no response, timeout, or unexpected output.

## Rules and limits

- `APP_MODE=server` requires `PUBLIC_URL` using `https` (plain `http` is allowed only for `localhost` and `127.0.0.1`).
- In server mode, every route requires a session except `GET /api/reachable`, `GET`/`POST`/`DELETE /api/session`, `POST /api/setup`, `POST /api/password-reset`, and `GET`/`POST /api/invitations/open/{token}`.
- `GET /api/reachable` returns only `{name, version, needs_sign_in}`.
- The first owner keeps what was made in personal mode.
- In server mode `/docs` and `/openapi.json` are off.
- With a `localhost` `PUBLIC_URL` the server listens on this computer only.
- Invitation and reset links are written to the log as `[hidden]`.
- Each log line is one JSON object with `time`, `level`, `message`, `request_id` and the IDs it is about. Sign-ins, wrong passwords, password changes, invitations, role changes, removed people, script keys and agent connections each leave a line. Emails, passwords and tokens never do. A wrong password is logged with the IP address.
- Removing an owner, or making them a member, cancels the invitations they made.
- Inviting a removed person again, and accepting with their old email address, brings back their account and history with the new name, role and password.
- There are no sign-in screens yet; these are API routes.
- Passwords are hashed with Argon2id (12 to 200 characters, no special characters required).
- Sessions are 32 random bytes stored as SHA-256 hashes, with `HttpOnly`, `SameSite=Lax` and `Secure` (except on localhost). They expire after 30 days or 7 days idle.
- Seven wrong passwords within 15 minutes from one IP address or for one account return 429. This counts sign-in and the current password when changing it. The answer does not say how many tries are allowed. Sign-ins of other people do not wait meanwhile.
- Forgotten password: run `make reset-password email=you@example.org` on the server to print a one-time 30-minute reset link. The app sends no email.
- Roles are `owner` and `member`. Only owners manage people, invitations and see email addresses. The last owner cannot be demoted or removed (409).
- Invitations are one-time 7-day links stored only as SHA-256 hashes.
- The app never starts a tunnel program itself.

## Checks

`tests/test_accounts.py`, `tests/test_accounts_safety.py`, `tests/test_people.py`, `tests/test_settings.py` and `tests/test_connection_check.py` cover sign-in, cookies, rate limits, setup, password reset, roles, invitations, history author names, `GET /api/reachable` and every connection-check result.
