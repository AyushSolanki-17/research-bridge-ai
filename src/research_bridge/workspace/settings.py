"""What the server needs to know before it starts. It is read from environment variables."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import URL

from research_bridge.workspace.database.address import parse_address

_PERSONAL = "personal"


class SettingsInvalid(Exception):
    """The server must not start with these settings. The message says what to change."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Checked settings. They exist only when the server may start."""

    database: URL
    web_folder: Path | None
    """The built web app. Without it, the server answers only `/api`."""


def read_settings(environment: Mapping[str, str]) -> Settings:
    """Check the environment. Raises SettingsInvalid or DatabaseAddressInvalid."""
    if environment.get("APP_MODE") != _PERSONAL:
        raise SettingsInvalid(
            "APP_MODE must be 'personal'. There is no sign-in yet, so the server only runs on "
            "a person's own computer. Start it with `make workspace` or `make workspace`."
        )
    if environment.get("K_SERVICE"):
        raise SettingsInvalid(
            "K_SERVICE is set, so this looks like Google Cloud Run. The personal mode has no "
            "sign-in and must never be hosted."
        )
    return Settings(
        database=parse_address(environment.get("DATABASE_URL", "")),
        web_folder=_read_web_folder(environment.get("WEB_DIR", "")),
    )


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
