"""Alembic runs this file for each upgrade. `upgrade.py` gives it the open connection."""

from alembic import context
from alembic.util import CommandError

connection = context.config.attributes.get("connection")
if connection is None:
    raise CommandError("Use `make db` to upgrade the database, not the alembic command.")

context.configure(connection=connection)
with context.begin_transaction():
    context.run_migrations()
