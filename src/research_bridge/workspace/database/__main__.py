"""The database commands: upgrade, backup and restore."""

import argparse
import logging
import os
import sys
from pathlib import Path

from research_bridge.workspace.database.address import parse_address
from research_bridge.workspace.database.backup import back_up, restore
from research_bridge.workspace.database.errors import DatabaseError
from research_bridge.workspace.database.upgrade import upgrade_database

logger = logging.getLogger("research_bridge.workspace.database")


def main(arguments: list[str] | None = None) -> int:
    """Run one command on the database in DATABASE_URL. Returns 0, or 1 if it could not."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    command = _read_command(arguments)
    try:
        address = parse_address(os.environ.get("DATABASE_URL", ""))
        if command.name == "backup":
            back_up(address, command.folder)
        elif command.name == "restore":
            restore(address, command.file)
        else:
            upgrade_database(address)
    except DatabaseError as error:
        # Without the traceback, because PostgreSQL's details can hold a person's data.
        logger.error("%s", error)  # noqa: TRY400
        return 1
    return 0


def _read_command(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m research_bridge.workspace.database")
    commands = parser.add_subparsers(dest="name")
    commands.add_parser("upgrade", help="build or upgrade the database (the default)")
    backup = commands.add_parser("backup", help="save a copy in a new file")
    # Outside the repository, so that deleting a work folder never deletes a backup.
    home_folder = Path.home() / ".research-bridge" / "backups"
    backup.add_argument("--folder", type=Path, default=home_folder)
    restoring = commands.add_parser("restore", help="replace the database with a backup")
    restoring.add_argument("file", type=Path)
    return parser.parse_args(arguments)


if __name__ == "__main__":
    sys.exit(main())
