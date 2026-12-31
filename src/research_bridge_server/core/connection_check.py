"""Check whether a server-mode PUBLIC_URL is reachable and properly configured."""

import argparse
import os
import ssl
import sys
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit

import httpx


class ConnectionStatus(StrEnum):
    """The result of calling PUBLIC_URL/api/reachable from outside."""

    ALL_GOOD = "all_good"
    PERSONAL_MODE = "personal_mode"
    WRONG_HOST = "wrong_host"
    WRONG_CERTIFICATE = "wrong_certificate"
    NO_ANSWER = "no_answer"


@dataclass(frozen=True, slots=True)
class ConnectionReport:
    """Structured result and human-readable explanation for one check."""

    status: ConnectionStatus
    message: str


def check_connection(
    public_url: str,
    *,
    client: httpx.Client | None = None,
) -> ConnectionReport:
    """Call PUBLIC_URL/api/reachable and classify what happened."""
    cleaned = public_url.strip().rstrip("/")
    if not cleaned:
        return _no_answer(
            "PUBLIC_URL is not set. Set PUBLIC_URL to your server address, such as "
            "https://lab.example.org."
        )
    if not _is_address(cleaned):
        return _no_answer(
            f"PUBLIC_URL is {cleaned}, which is not an address. Set it like "
            "https://lab.example.org."
        )
    if client is not None:
        return _call(client, cleaned)
    with httpx.Client(timeout=10.0, follow_redirects=False) as own_client:
        return _call(own_client, cleaned)


def _call(client: httpx.Client, cleaned: str) -> ConnectionReport:
    try:
        response = client.get(f"{cleaned}/api/reachable")
    except httpx.HTTPError as error:
        if isinstance(error, httpx.ConnectError) and _is_certificate_error(error):
            return ConnectionReport(
                ConnectionStatus.WRONG_CERTIFICATE,
                f"The HTTPS certificate for {cleaned} could not be verified. "
                "Check Caddy or your tunnel configuration.",
            )
        return _no_answer(
            f"No answer from {cleaned}. Check that the server and tunnel are running."
        )
    return _classify_response(cleaned, response)


def _no_answer(message: str) -> ConnectionReport:
    return ConnectionReport(ConnectionStatus.NO_ANSWER, message)


def _classify_refusal(cleaned: str, detail: str) -> ConnectionReport:
    if any(sign in detail for sign in _PERSONAL_MODE_REFUSALS):
        return _personal_mode(cleaned)
    message = (
        f"The server at {cleaned} refused this host name. "
        "Set PUBLIC_URL to match the exact address people open."
        if "Open Research Bridge at" in detail
        else f"The server at {cleaned} returned 403. Check Host and PUBLIC_URL."
    )
    return ConnectionReport(ConnectionStatus.WRONG_HOST, message)


def _is_address(text: str) -> bool:
    try:
        parts = urlsplit(text)
        parts.port  # noqa: B018 (reading it raises when the port is not a number)
    except ValueError:
        return False
    return parts.scheme in {"http", "https"} and bool(parts.hostname)


def _personal_mode(cleaned: str) -> ConnectionReport:
    return ConnectionReport(
        ConnectionStatus.PERSONAL_MODE,
        f"{cleaned} is running in personal mode without sign-in. "
        "Stop any tunnel and restart with APP_MODE=server and PUBLIC_URL.",
    )


# Personal mode refuses other names and computers before it says anything else.
_PERSONAL_MODE_REFUSALS = ("at http://127.0.0.1:", "Only the computer that runs")
_HTTP_OK = 200
_HTTP_FORBIDDEN = 403


def _classify_response(cleaned: str, response: httpx.Response) -> ConnectionReport:
    if response.status_code == _HTTP_FORBIDDEN:
        return _classify_refusal(cleaned, _safe_detail(response))
    if response.status_code != _HTTP_OK:
        return _no_answer(f"Unexpected status {response.status_code} from {cleaned}/api/reachable.")
    try:
        data = response.json()
    except ValueError:
        return _no_answer(f"{cleaned}/api/reachable did not return JSON.")
    if not isinstance(data, dict) or "needs_sign_in" not in data:
        return _no_answer(f"{cleaned}/api/reachable did not return the expected status fields.")
    if data["needs_sign_in"] is False:
        return _personal_mode(cleaned)
    return ConnectionReport(
        ConnectionStatus.ALL_GOOD,
        f"All good: {cleaned} answered over server mode and requires sign-in.",
    )


def _is_certificate_error(error: BaseException) -> bool:
    current: BaseException | None = error
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (ssl.SSLCertVerificationError, ssl.SSLError)):
            return True
        text = str(current).lower()
        if "certificate" in text or "ssl" in text:
            return True
        current = current.__cause__ or current.__context__
    return False


def _safe_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    if isinstance(body, dict):
        detail = body.get("detail")
        if isinstance(detail, str):
            return detail
    return ""


def main() -> int:
    """Check PUBLIC_URL from the command line."""
    parser = argparse.ArgumentParser(prog="python -m research_bridge_server.core.connection_check")
    parser.add_argument("url", nargs="?", default=os.getenv("PUBLIC_URL", ""))
    arguments = parser.parse_args()

    report = check_connection(arguments.url)
    stream = sys.stdout if report.status == ConnectionStatus.ALL_GOOD else sys.stderr
    stream.write(f"{report.message}\n")
    return 0 if report.status == ConnectionStatus.ALL_GOOD else 1


if __name__ == "__main__":
    sys.exit(main())
