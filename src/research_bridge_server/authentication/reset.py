"""Creates a one-time password reset link. `make reset-password` runs it."""

import argparse
import os
import sys
from datetime import UTC, datetime

from research_bridge_server.authentication.service import AuthenticationService
from research_bridge_server.core.config import AppMode, SettingsInvalid, read_settings
from research_bridge_server.core.exceptions import ProductError
from research_bridge_server.database.engine import open_engine, transaction
from research_bridge_server.database.exceptions import DatabaseAddressInvalid


def _read_server_settings() -> tuple[object, str]:
    settings = read_settings(os.environ)
    if settings.mode != AppMode.SERVER or settings.public_address is None:
        raise SettingsInvalid(
            "Password reset links are only used in server mode. Set APP_MODE=server and PUBLIC_URL."
        )
    return settings.database, settings.public_address.url


def main() -> int:
    """Generate and print a 30-minute one-time password reset link."""
    parser = argparse.ArgumentParser(prog="python -m research_bridge_server.authentication.reset")
    parser.add_argument("email", help="email address of the account to reset")
    arguments = parser.parse_args()

    try:
        database, public_url = _read_server_settings()
    except (SettingsInvalid, DatabaseAddressInvalid) as error:
        sys.stderr.write(f"{error}\n")
        return 1

    engine = open_engine(database)  # type: ignore[arg-type]
    try:
        with transaction(engine) as connection:
            service = AuthenticationService(connection, datetime.now(UTC))
            token = service.create_password_reset(arguments.email)
    except ProductError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    finally:
        engine.dispose()

    sys.stdout.write(f"{public_url}/reset-password/{token}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
