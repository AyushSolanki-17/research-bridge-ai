"""What the server needs to know before it starts. It is read from environment variables."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from urllib.parse import SplitResult, urlsplit

from sqlalchemy import URL

from research_bridge_server.database.address import parse_address

_LOCAL_HOSTNAMES = frozenset({"localhost", "127.0.0.1"})


class AppMode(StrEnum):
    """How the server is run: on one computer without sign-in, or shared with passwords."""

    PERSONAL = "personal"
    SERVER = "server"


class SettingsInvalid(Exception):
    """The server must not start with these settings. The message says what to change."""


@dataclass(frozen=True, slots=True)
class PublicAddress:
    """The checked PUBLIC_URL that a server-mode app answers for."""

    url: str
    origin: str
    host: str
    hostname: str
    cookie_secure: bool


@dataclass(frozen=True, slots=True)
class Settings:
    """Checked settings. They exist only when the server may start."""

    mode: AppMode
    database: URL
    web_folder: Path | None
    """The built web app. Without it, the server answers only `/api`."""
    public_address: PublicAddress | None = None
    """Set only when mode is 'server'."""
    artifacts_url: str | None = None
    """Separate origin for safely rendering agent-made pages."""


def _host_of(address: str) -> str:
    return urlsplit(address).hostname or ""


def read_settings(environment: Mapping[str, str]) -> Settings:
    """Check the environment. Raises SettingsInvalid or DatabaseAddressInvalid."""
    raw_mode = environment.get("APP_MODE", "")
    artifacts_url = _read_artifacts_url(environment.get("ARTIFACTS_URL", ""))
    if raw_mode == AppMode.PERSONAL:
        if environment.get("K_SERVICE"):
            raise SettingsInvalid(
                "K_SERVICE is set, so this looks like Google Cloud Run. The personal mode has no "
                "sign-in and must never be hosted. Set APP_MODE=server and PUBLIC_URL instead."
            )
        return Settings(
            mode=AppMode.PERSONAL,
            database=parse_address(environment.get("DATABASE_URL", "")),
            web_folder=_read_web_folder(environment.get("WEB_DIR", "")),
            artifacts_url=artifacts_url,
        )
    if raw_mode == AppMode.SERVER:
        public_address = _read_public_address(environment.get("PUBLIC_URL", ""))
        if artifacts_url and _host_of(artifacts_url) == _host_of(public_address.origin):
            raise SettingsInvalid(
                "ARTIFACTS_URL must have another host name than PUBLIC_URL, because a browser "
                "sends cookies to every port of a host."
            )
        return Settings(
            mode=AppMode.SERVER,
            database=parse_address(environment.get("DATABASE_URL", "")),
            web_folder=_read_web_folder(environment.get("WEB_DIR", "")),
            public_address=public_address,
            artifacts_url=artifacts_url,
        )
    raise SettingsInvalid(
        "APP_MODE must be 'personal' or 'server'. Start personal mode with `make start`, "
        "or set APP_MODE=server and PUBLIC_URL for a shared server."
    )


def _read_public_address(raw_url: str) -> PublicAddress:
    cleaned = raw_url.strip().rstrip("/")
    if not cleaned:
        raise SettingsInvalid(
            "APP_MODE=server requires PUBLIC_URL. Set PUBLIC_URL to the full address people open, "
            "such as https://lab.example.org or http://localhost:8000."
        )
    parsed = urlsplit(cleaned)
    hostname = parsed.hostname
    if parsed.scheme not in {"http", "https"} or not hostname or not parsed.netloc:
        raise SettingsInvalid(
            "PUBLIC_URL must be a full http or https address, such as https://lab.example.org "
            "or http://localhost:8000."
        )
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise SettingsInvalid(
            "PUBLIC_URL must not include a path, query or fragment. Use only scheme and host, "
            "such as https://lab.example.org."
        )
    is_local = hostname in _LOCAL_HOSTNAMES
    if parsed.scheme != "https" and not is_local:
        raise SettingsInvalid(
            "PUBLIC_URL must use https in server mode. Plain http is only allowed for localhost."
        )
    host = _host_as_browsers_write_it(parsed, hostname)
    origin = f"{parsed.scheme}://{host}"
    return PublicAddress(
        url=origin,
        origin=origin,
        host=host,
        hostname=hostname,
        cookie_secure=not is_local,
    )


def _host_as_browsers_write_it(parsed: SplitResult, hostname: str) -> str:
    """Return the host in lower case and without the port that the scheme already means.

    A browser sends `Origin` like this, so anything else would refuse every change.
    """
    try:
        port = parsed.port
    except ValueError:
        raise SettingsInvalid("PUBLIC_URL has a port that is not a number.") from None
    name = f"[{hostname}]" if ":" in hostname else hostname
    if port is None or port == {"http": 80, "https": 443}[parsed.scheme]:
        return name
    return f"{name}:{port}"


def _read_artifacts_url(raw_url: str) -> str | None:
    cleaned = raw_url.strip().rstrip("/")
    if not cleaned:
        return None
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise SettingsInvalid(
            "ARTIFACTS_URL must be a full http or https origin such as "
            "https://artifacts.example.org."
        )
    return f"{parsed.scheme}://{parsed.netloc}"


def _read_web_folder(text: str) -> Path | None:
    if not text:
        return None
    folder = Path(text).resolve()
    if not (folder / "index.html").is_file():
        raise SettingsInvalid(
            f"WEB_DIR is {folder}, which has no index.html. Build the web app with "
            "`npm run build` and name its dist folder."
        )
    return folder
