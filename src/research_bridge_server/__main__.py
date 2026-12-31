"""Start the server: `python -m research_bridge_server [--reload] [--port PORT]`."""

import argparse
import logging
import logging.config
import os
import sys

import uvicorn

from research_bridge_server.core.config import AppMode, SettingsInvalid, read_settings
from research_bridge_server.core.log_config import JSON_LOG_CONFIG, LOG_CONFIG
from research_bridge_server.database.exceptions import DatabaseAddressInvalid

_ONLY_THIS_COMPUTER = "127.0.0.1"
_ALL_INTERFACES = "0.0.0.0"  # noqa: S104 (server mode listens for other computers behind HTTPS)
_DEFAULT_PORT = 8000

logger = logging.getLogger("research_bridge_server")


def main() -> int:
    """Start the server. Returns 1 if the settings do not allow it."""
    parser = argparse.ArgumentParser(prog="python -m research_bridge_server")
    parser.add_argument("--reload", action="store_true", help="restart after each code change")
    parser.add_argument(
        "--port", type=int, default=_DEFAULT_PORT, help="port to listen on (default: 8000)"
    )
    arguments = parser.parse_args()

    is_shared = os.environ.get("APP_MODE") == AppMode.SERVER
    log_config = JSON_LOG_CONFIG if is_shared else LOG_CONFIG
    logging.config.dictConfig(log_config)
    try:
        settings = read_settings(os.environ)
    except (SettingsInvalid, DatabaseAddressInvalid) as error:
        logger.error("%s", error)  # noqa: TRY400 (the message says what to do)
        return 1

    if settings.mode == AppMode.SERVER and settings.public_address is not None:
        # A localhost address has no HTTPS, so passwords must not cross the network.
        host = _ALL_INTERFACES if settings.public_address.cookie_secure else _ONLY_THIS_COMPUTER
        logger.info("Research Bridge is running in server mode at %s", settings.public_address.url)
    else:
        host = _ONLY_THIS_COMPUTER
        logger.info("Research Bridge is at http://%s:%s", host, arguments.port)

    uvicorn.run(
        "research_bridge_server.app:create_app",
        factory=True,
        host=host,
        port=arguments.port,
        reload=arguments.reload,
        # RequestGate logs each request, without its query.
        access_log=False,
        log_config=log_config,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
