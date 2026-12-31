"""The database server that tests use. `make check` starts it."""

from sqlalchemy import URL, NullPool, create_engine, text

from research_bridge.workspace.database.address import parse_address

# Fixed, so that a test can never reach a real database through DATABASE_URL.
LOCAL_SERVER = parse_address("postgresql://research_bridge:local-only@127.0.0.1:5433/postgres")


def run_sql(address: URL, statement: str, **values: str) -> list[tuple[object, ...]]:
    engine = create_engine(address, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        result = connection.execute(text(statement), values)
        return [tuple(row) for row in result] if result.returns_rows else []


def full_text(address: URL) -> str:
    return address.render_as_string(hide_password=False)


def databases_starting_with(name: str | None) -> list[str]:
    """A restore makes more databases, whose names start with the first one's."""
    find = "SELECT datname FROM pg_database WHERE starts_with(datname, :name) ORDER BY 1"
    return [str(found) for (found,) in run_sql(LOCAL_SERVER, find, name=str(name))]
