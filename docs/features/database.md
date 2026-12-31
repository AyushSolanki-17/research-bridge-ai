# Database

One command builds a new PostgreSQL database, or upgrades an older one, and keeps its records.

## Use it

Docker must be running.

| You want to | Do this |
|---|---|
| Build or upgrade the local database | `make db` |
| Change the tables | `make migration name="add projects"`, fill in the new file, then `make db` |
| Save a copy | `make backup` |
| Put a copy back | Stop the server, then `make restore file=<backup>` |
| Use another database | Set `DATABASE_URL`, such as `postgresql://user:password@host:5432/name` |
| Upgrade another database, without Docker | Set `DATABASE_URL`, then `python -m research_bridge.workspace.database` |
| Look inside the local one | `docker compose exec database psql -U research_bridge` |
| Stop the local server and keep its records | `docker compose down` |

A **migration** is a small file with one change to the tables. The database remembers the last one it had, in its `alembic_version` table, so an upgrade runs only the new ones.

## How it works

1. `make db` starts the server in [compose.yaml](../../compose.yaml): PostgreSQL 18 on port 5433, open only to this computer.
2. [`__main__.py`](../../src/research_bridge/workspace/database/__main__.py) reads `DATABASE_URL`. [`address.py`](../../src/research_bridge/workspace/database/address.py) checks it.
3. [`upgrade.py`](../../src/research_bridge/workspace/database/upgrade.py) takes a lock, creates the database if it is missing, and starts Alembic, the tool that runs migrations.
4. Alembic runs [`migrations/env.py`](../../src/research_bridge/workspace/database/migrations/env.py), then each new file in `migrations/versions/`, in order.

`make migration` copies [`script.py.mako`](../../src/research_bridge/workspace/database/migrations/script.py.mako). Its settings are under `tool.alembic` in `pyproject.toml`.

The server uses [`connection.py`](../../src/research_bridge/workspace/database/connection.py): one transaction for each request, so everything it does is saved, or nothing.

## Backups

`make backup` writes a file with the date in its name to `~/.research-bridge/backups`. Only you can read it. The server may keep running. For real safety, copy the file to another disk.

`make restore file=...` works in this order, in [`backup.py`](../../src/research_bridge/workspace/database/backup.py):

1. It stops if the server runs. The server holds a lock on a file in `~/.research-bridge/locks`, see [`in_use.py`](../../src/research_bridge/workspace/database/in_use.py), so this works even when the server has no connection open. It also stops if any other program is connected.
2. It restores into a new database beside the old one, and upgrades it.
3. It swaps their names in one step. The old database is kept, and the last line says how to remove it.

If a step fails, the new database is removed and the old one is unchanged. A server cannot start during a restore. Backup and restore work only for the local database on port 5433. They use PostgreSQL's tools inside its container.

## Rebuild before the first release

Needed only when a migration that your database already had was edited or replaced. **This deletes every record in the database.** Stop the server, then:

```sh
make backup
docker compose exec database dropdb -U research_bridge research_bridge
make db
```

The last word of the second line is the database's name. The backup keeps the old tables. `make restore` refuses it when its migration was replaced, and leaves old tables in place when it was only edited. To read those records again, use the code from the day of the backup.

## Rules and limits

- All migrations of one upgrade are kept, or none. So a migration cannot use statements that PostgreSQL refuses in a transaction, such as `CREATE INDEX CONCURRENTLY`.
- Two upgrades started at once are safe. The second waits for the first.
- Until the first release, migrations may be edited or replaced. From then on, a released one is never edited, and a new one corrects it. The person says when that is, see [decision 1](../decisions/0001-database-changes.md).
- A database that already had a migration does not run it again. After editing one, [rebuild](#rebuild-before-the-first-release) your database.
- `make db` never empties a database.
- Migrations form one line. A test fails when two branches add one after the same migration.
- Errors never contain the password. They show only PostgreSQL's short reason, and leave out its details, which can hold a whole record.
- The database user must be allowed to connect to the server's `postgres` database, and to create databases if ours is missing.
- All work folders share one local server and, unless you set `DATABASE_URL`, one database. A branch with a new migration should use its own, see [debugging.md](../debugging.md#database).
- Old databases kept by a restore are never removed automatically.

## Checks

`uv run pytest tests/test_database.py` covers building, upgrading with records, repeating, a failed upgrade, two at once, newer databases, missing permission and wrong addresses. It uses the real local server. Each test makes its own database and removes it, and never uses `DATABASE_URL`. `tests/workspace/test_backup.py` makes real backups and restores, also with a running server, half a file and a wrong file. `make check` starts the server first. If you run `pytest` alone, run `make db-server` before it.
