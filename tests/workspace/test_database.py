"""These tests need the local database server. `make check` starts it."""

import shutil
import threading
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from local_database import LOCAL_SERVER, full_text, run_sql

from research_bridge.workspace.database.__main__ import main
from research_bridge.workspace.database.address import parse_address
from research_bridge.workspace.database.errors import (
    DatabaseAddressInvalid,
    DatabaseUnavailable,
    DatabaseUpgradeFailed,
)
from research_bridge.workspace.database.upgrade import MIGRATIONS, upgrade_database

CREATE_PAPERS = "op.execute('CREATE TABLE papers (title text NOT NULL)')"
ADD_YEAR = "op.execute('ALTER TABLE papers ADD COLUMN year integer')"
FAIL = "op.execute('SELECT * FROM missing_table')"


@pytest.fixture
def migrations(tmp_path: Path) -> Path:
    """The product's migration folder, without its migrations."""
    return Path(
        shutil.copytree(
            MIGRATIONS, tmp_path / "migrations", ignore=shutil.ignore_patterns("versions")
        )
    )


def add_migration(migrations: Path, revision: str, after: str | None, step: str) -> None:
    versions = migrations / "versions"
    versions.mkdir(exist_ok=True)
    (versions / f"{revision}.py").write_text(
        "from alembic import op\n"
        f"revision = {revision!r}\n"
        f"down_revision = {after!r}\n"
        "def upgrade():\n"
        f"    {step}\n"
    )


def test_a_new_database_is_built(address, migrations):
    add_migration(migrations, "one", None, CREATE_PAPERS)

    upgrade_database(address, migrations)

    assert run_sql(address, "SELECT title FROM papers") == []


def test_an_older_database_is_upgraded_and_keeps_its_records(address, migrations):
    add_migration(migrations, "one", None, CREATE_PAPERS)
    upgrade_database(address, migrations)
    run_sql(address, "INSERT INTO papers VALUES ('Attention')")
    add_migration(migrations, "two", "one", ADD_YEAR)

    upgrade_database(address, migrations)

    assert run_sql(address, "SELECT title, year FROM papers") == [("Attention", None)]


def test_upgrading_again_changes_nothing(address, migrations):
    add_migration(migrations, "one", None, CREATE_PAPERS)
    upgrade_database(address, migrations)
    run_sql(address, "INSERT INTO papers VALUES ('Attention')")

    upgrade_database(address, migrations)

    assert run_sql(address, "SELECT title FROM papers") == [("Attention",)]


def test_a_failed_upgrade_leaves_the_tables_as_they_were(address, migrations):
    add_migration(migrations, "one", None, CREATE_PAPERS)
    upgrade_database(address, migrations)
    add_migration(migrations, "two", "one", ADD_YEAR)
    add_migration(migrations, "three", "two", FAIL)

    with pytest.raises(DatabaseUpgradeFailed, match='"missing_table" does not exist'):
        upgrade_database(address, migrations)

    columns = "SELECT column_name FROM information_schema.columns WHERE table_name = 'papers'"
    assert run_sql(address, columns) == [("title",)]
    assert run_sql(address, "SELECT version_num FROM alembic_version") == [("one",)]


def test_a_database_from_newer_code_is_refused(address, migrations):
    add_migration(migrations, "one", None, CREATE_PAPERS)
    upgrade_database(address, migrations)
    (migrations / "versions" / "one.py").unlink()

    with pytest.raises(DatabaseUpgradeFailed, match="'one'"):
        upgrade_database(address, migrations)


def test_two_upgrades_at_once_both_succeed(address, migrations):
    add_migration(migrations, "one", None, CREATE_PAPERS)
    start = threading.Barrier(2)
    failures = []

    def upgrade() -> None:
        start.wait()
        try:
            upgrade_database(address, migrations)
        except Exception as error:  # noqa: BLE001 (the test reports it below)
            failures.append(error)

    threads = [threading.Thread(target=upgrade) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert failures == []
    assert run_sql(address, "SELECT version_num FROM alembic_version") == [("one",)]


def test_a_user_who_may_not_create_databases_is_told_so(address):
    role = f"test-{uuid4().hex}"
    run_sql(LOCAL_SERVER, f"CREATE ROLE \"{role}\" LOGIN PASSWORD 'local-only'")
    try:
        with pytest.raises(DatabaseUpgradeFailed, match="permission denied"):
            upgrade_database(address.set(username=role))
    finally:
        run_sql(LOCAL_SERVER, f'DROP ROLE "{role}"')


def test_the_command_builds_the_product_database(address, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", full_text(address))

    assert main([]) == 0

    assert run_sql(address, "SELECT to_regclass('alembic_version') IS NOT NULL") == [(True,)]


def test_the_command_fails_without_an_address(monkeypatch, caplog):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert main([]) == 1

    assert "DATABASE_URL is missing" in caplog.text


def test_the_product_migrations_form_one_line():
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))

    assert len(ScriptDirectory.from_config(config).get_heads()) <= 1


def test_a_server_that_does_not_answer_is_reported_without_the_password():
    stopped = parse_address("postgresql://someone:private-word@127.0.0.1:1/research_bridge")

    with pytest.raises(DatabaseUnavailable, match=r"127\.0\.0\.1:1") as failure:
        upgrade_database(stopped)

    assert "private-word" not in str(failure.value)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "private-word",
        "postgresql://user:private-word@localhost:port/research_bridge",
        "mysql://user:private-word@localhost/research_bridge",
        "postgresql://user:private-word@localhost",
    ],
)
def test_a_wrong_address_is_refused_without_repeating_it(text):
    with pytest.raises(DatabaseAddressInvalid, match="DATABASE_URL") as failure:
        parse_address(text)

    assert "private-word" not in str(failure.value)
