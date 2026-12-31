# 1. Database changes go forward only after the first release

22 December 2026. Changed the same day: the tables may change freely until the first release. PostgreSQL, SQLAlchemy and Alembic were already chosen in [architecture.md](../architecture.md).

**Problem:** tables change while they hold a person's records, on many computers and later on a server.

**Decision:** each change is an Alembic migration.

- *Until the first release:* migrations may be edited, merged or replaced, and a local database rebuilt. Older tables need not keep working.
- *From the first release on:* a released migration is never edited. A new one corrects a mistake. The person says when the first release happens.

A database is never emptied by itself. Rebuilding is a separate step, after a backup. All migrations of one upgrade run in one transaction. An explicit command runs them, never the web server when it starts. Local databases and tests use real PostgreSQL 18 in Docker, on port 5433.

**Other options:**
- *A way back in each migration:* it is rarely tested, and going back often deletes records. A failed upgrade already changes nothing.
- *Upgrade when the web server starts:* several copies start at once when hosted, and a failed change would stop them all.
- *SQLite for tests:* it behaves differently, so tests would pass on code that fails for people.

**What it costs us:** Docker is needed to develop and to run the checks. Undoing a released change needs a new migration or a backup. Think again when a table is so large that changing it in one transaction blocks people. Check that Cloud SQL offers this PostgreSQL version before the first deployment.
