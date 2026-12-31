"""Real backups and restores, on databases and folders that exist only for the test."""

import pytest
from fastapi.testclient import TestClient
from local_database import LOCAL_SERVER, databases_starting_with, full_text, run_sql

from research_bridge.workspace.api import create_app
from research_bridge.workspace.database.__main__ import main
from research_bridge.workspace.database.backup import back_up, restore
from research_bridge.workspace.database.errors import (
    BackupFailed,
    DatabaseInUse,
    RestoreFailed,
)
from research_bridge.workspace.database.in_use import restore_runs
from research_bridge.workspace.database.upgrade import upgrade_database

READ_PAPERS = "SELECT title FROM papers"


@pytest.fixture
def saved(address):
    """A database with one record."""
    upgrade_database(address)
    run_sql(address, "CREATE TABLE papers (title text)")
    run_sql(address, "INSERT INTO papers VALUES ('Attention')")
    return address


def test_a_backup_brings_back_what_was_lost_and_keeps_the_old_database(saved, tmp_path):
    file = back_up(saved, tmp_path)
    run_sql(saved, "UPDATE papers SET title = 'Written after the backup'")

    restore(saved, file)

    assert run_sql(saved, READ_PAPERS) == [("Attention",)]
    current, old = databases_starting_with(saved.database)
    assert current == saved.database
    assert run_sql(saved.set(database=old), READ_PAPERS) == [("Written after the backup",)]


def test_a_backup_is_restored_on_a_computer_without_the_database(saved, tmp_path):
    file = back_up(saved, tmp_path)
    run_sql(LOCAL_SERVER, f'DROP DATABASE "{saved.database}"')

    restore(saved, file)

    assert run_sql(saved, READ_PAPERS) == [("Attention",)]
    assert databases_starting_with(saved.database) == [saved.database]


def test_an_older_backup_is_upgraded(address, tmp_path):
    run_sql(LOCAL_SERVER, f'CREATE DATABASE "{address.database}"')
    file = back_up(address, tmp_path)

    restore(address, file)

    assert run_sql(address, "SELECT to_regclass('alembic_version') IS NOT NULL") == [(True,)]


def test_only_the_owner_can_read_a_backup(saved, tmp_path):
    file = back_up(saved, tmp_path / "backups")

    assert file.stat().st_mode & 0o777 == 0o600
    assert file.parent.stat().st_mode & 0o777 == 0o700


def test_the_commands_use_the_home_folder(saved, home, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", full_text(saved))

    assert main(["backup"]) == 0
    [file] = (home / ".research-bridge" / "backups").iterdir()
    run_sql(saved, "DELETE FROM papers")
    assert main(["restore", str(file)]) == 0

    assert run_sql(saved, READ_PAPERS) == [("Attention",)]


def assert_unchanged(address) -> None:
    assert run_sql(address, READ_PAPERS) == [("Attention",)]
    assert databases_starting_with(address.database) == [address.database]


def test_a_restore_is_refused_while_the_server_runs_without_a_connection(saved, tmp_path):
    file = back_up(saved, tmp_path)
    app = create_app({"APP_MODE": "personal", "DATABASE_URL": full_text(saved)})

    with TestClient(app):
        assert app.state.engine.pool.checkedin() == 0
        with pytest.raises(DatabaseInUse, match="Stop the server"):
            restore(saved, file)

    assert_unchanged(saved)
    restore(saved, file)


def test_the_server_does_not_start_during_a_restore(saved):
    app = create_app({"APP_MODE": "personal", "DATABASE_URL": full_text(saved)})

    with (
        restore_runs(saved),
        pytest.raises(DatabaseInUse, match="being restored"),
        TestClient(app),
    ):
        pass


def test_a_restore_is_refused_while_another_program_is_connected(saved, tmp_path):
    file = back_up(saved, tmp_path)
    app = create_app({"APP_MODE": "personal", "DATABASE_URL": full_text(saved)})

    with app.state.engine.connect(), pytest.raises(DatabaseInUse, match="Another program"):
        restore(saved, file)

    app.state.engine.dispose()
    assert_unchanged(saved)


def test_a_file_that_is_no_backup_changes_nothing(saved, tmp_path):
    file = tmp_path / "holiday.jpg"
    file.write_text("not a backup")

    with pytest.raises(RestoreFailed, match="valid archive"):
        restore(saved, file)

    assert_unchanged(saved)


def test_half_a_backup_changes_nothing(saved, tmp_path):
    file = back_up(saved, tmp_path)
    file.write_bytes(file.read_bytes()[:-200])

    with pytest.raises(RestoreFailed):
        restore(saved, file)

    assert_unchanged(saved)


def test_a_missing_file_is_named(saved, tmp_path):
    with pytest.raises(RestoreFailed, match="There is no backup file"):
        restore(saved, tmp_path / "nothing.dump")


def test_a_failed_backup_leaves_no_file(address, tmp_path):
    with pytest.raises(BackupFailed, match="does not exist"):
        back_up(address, tmp_path)

    assert list(tmp_path.iterdir()) == []


def test_only_the_local_database_is_backed_up_and_restored(address, tmp_path):
    hosted = address.set(host="db.example")

    with pytest.raises(BackupFailed, match=r"db\.example"):
        back_up(hosted, tmp_path)
    with pytest.raises(RestoreFailed, match=r"db\.example"):
        restore(hosted, tmp_path)
