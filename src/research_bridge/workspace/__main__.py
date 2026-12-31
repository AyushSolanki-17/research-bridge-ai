"""The command that starts the server: `python -m research_bridge.workspace [--reload]`."""

import argparse
import logging
import logging.config
import os
import sys

import uvicorn

from research_bridge.workspace.database.errors import DatabaseAddressInvalid
from research_bridge.workspace.logs import LOG_CONFIG
from research_bridge.workspace.settings import SettingsInvalid, read_settings

_ONLY_THIS_COMPUTER = "127.0.0.1"
_PORT = 8000

logger = logging.getLogger("research_bridge.workspace")


def main() -> int:
    """Start the server. Returns 1 if the settings do not allow it."""
    parser = argparse.ArgumentParser(prog="python -m research_bridge.workspace")
    parser.add_argument("--reload", action="store_true", help="restart after each code change")
    arguments = parser.parse_args()

    logging.config.dictConfig(LOG_CONFIG)
    try:
        read_settings(os.environ)
    except (SettingsInvalid, DatabaseAddressInvalid) as error:
        logger.error("%s", error)  # noqa: TRY400 (the message says what to do)
        return 1

    logger.info("Research Bridge is at http://%s:%s", _ONLY_THIS_COMPUTER, _PORT)
    uvicorn.run(
        "research_bridge.workspace.api:create_app",
        factory=True,
        host=_ONLY_THIS_COMPUTER,
        port=_PORT,
        reload=arguments.reload,
        # RequestGate logs each request, without its query.
        access_log=False,
        log_config=LOG_CONFIG,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
