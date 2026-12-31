# Server mode and reaching your server

Run Research Bridge on a shared server with passwords, invitations and two roles (`owner` and `member`), so another computer, a phone, Google Colab or Kaggle can reach it over HTTPS.

## Why `localhost` does not work from Colab or Kaggle

Colab and Kaggle notebooks run on Google's computers, not on yours. Inside a notebook, `localhost` points to that remote machine. To reach your self-hosted Research Bridge app from a notebook, phone or lab machine, the server needs an address on the internet over HTTPS.

## Before you open any tunnel or port

**Always turn on server mode before opening a tunnel or exposing the server.** Never expose `personal` mode (`APP_MODE=personal`), because it has no sign-in.

1. Set the environment variables:

```sh
export APP_MODE=server
export PUBLIC_URL=https://your-address.example
export DATABASE_URL=postgresql://research_bridge:local-only@127.0.0.1:5433/research_bridge
```

2. Run migrations (`python -m research_bridge_server.database`), then start the server:

```sh
uv run python -m research_bridge_server
```

3. On the first start, the terminal prints a one-time setup code. Open `/api/setup` (or the setup screen) with your name, email, password (12 to 200 characters) and that code to create the first owner.

## Three ways to reach your server

Commands below were checked against the official documentation on 2026-12-31.

### 1. A tunnel from your own computer (simplest)

- **Cloudflare Quick Tunnel** (free, no account needed; gets a **new random address at each start**):

  ```sh
  cloudflared tunnel --url http://127.0.0.1:8000
  ```

  Start Research Bridge in server mode with the printed `https://*.trycloudflare.com` address as `PUBLIC_URL`. Quick Tunnels are meant for temporary sharing and testing, and support up to 200 in-flight requests.

- **Tailscale Funnel** (stable address for your Tailscale node; public HTTPS ports are `443`, `8443` or `10000`):

  ```sh
  tailscale funnel 8000
  ```

  Stop sharing with `tailscale funnel 8000 off`.

### 2. A small rented server with Caddy for HTTPS

Run the server profile in [compose.yaml](../../compose.yaml) with `APP_MODE=server` and your domain as `PUBLIC_URL`, and place Caddy in front of `127.0.0.1:8000` so Caddy manages TLS certificates automatically:

```caddyfile
lab.example.org {
    reverse_proxy 127.0.0.1:8000
}
```

### 3. No public address at all (run file)

If you cannot or do not want to expose a server on the internet, run the notebook offline and bring the results back with a run file instead of connecting directly.

## Check your connection

```sh
PUBLIC_URL=https://lab.example.org make check-connection
```

[`connection_check.py`](../../src/research_bridge_server/connection_check.py) calls `GET PUBLIC_URL/api/reachable` from outside and tells apart:

- `all_good` — server mode answered and requires sign-in.
- `personal_mode` — personal mode is exposed without sign-in. Close the tunnel and switch to `APP_MODE=server`.
- `wrong_host` — the server refused the `Host` header (403). Update `PUBLIC_URL` to match the exact address people open.
- `wrong_certificate` — TLS certificate verification failed.
- `no_answer` — no response, timeout, or unexpected output.

## Rules and limits

- `APP_MODE=server` requires `PUBLIC_URL` using `https` (plain `http` is allowed only for `localhost` and `127.0.0.1`).
- In server mode, every route requires a session except `GET /api/reachable`, `GET`/`POST`/`DELETE /api/session`, `POST /api/setup`, `POST /api/password-reset`, and `GET`/`POST /api/invitations/open/{token}`.
- `GET /api/reachable` returns only `{name, version, needs_sign_in}`.
- Passwords are hashed with Argon2id (12 to 200 characters, no special characters required).
- Sessions are 32 random bytes stored as SHA-256 hashes, with `HttpOnly`, `SameSite=Lax` and `Secure` (except on localhost). They expire after 30 days or 7 days idle.
- Ten failed sign-in attempts within 15 minutes from one IP address or for one account return 429.
- Forgotten password: run `make reset-password email=you@example.org` on the server to print a one-time 30-minute reset link. The app sends no email.
- Roles are `owner` and `member`. Only owners manage people, invitations and see email addresses. The last owner cannot be demoted or removed (409).
- Invitations are one-time 7-day links stored only as SHA-256 hashes.
- The app never starts a tunnel program itself.

## Checks

`tests/test_accounts.py`, `tests/test_people.py`, `tests/test_settings.py` and `tests/test_connection_check.py` cover sign-in, cookies, rate limits, setup, password reset, roles, invitations, history author names, `GET /api/reachable` and every connection-check result.
