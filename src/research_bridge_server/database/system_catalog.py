"""Asks PostgreSQL which databases it has and who uses them."""

from sqlalchemy import URL, Connection, String, column, func, select, table

_databases = table("pg_database", column("datname", String))
_connections = table("pg_stat_activity", column("datname", String))


def database_exists(server: Connection, address: URL) -> bool:
    """Return True if the server already has a database with this name."""
    found = select(func.count()).select_from(_databases)
    return bool(server.scalar(found.where(_databases.c.datname == address.database)))


def is_connected(server: Connection, address: URL) -> bool:
    """Return True if any program is connected to this database."""
    found = select(func.count()).select_from(_connections)
    return bool(server.scalar(found.where(_connections.c.datname == address.database)))
