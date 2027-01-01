"""Repository lookup of runs by commit SHA."""

from sqlalchemy import Connection, select

from research_bridge_server.database.tables.runs import runs_table
from research_bridge_server.github.models import CommitRun


class CommitRunRepository:
    """Finds runs recorded against a commit SHA for one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def list_by_commit(self, project_id: str, sha: str) -> list[CommitRun]:
        """Return all runs in a project recorded with this commit SHA."""
        rows = self._conn.execute(
            select(
                runs_table.c.id,
                runs_table.c.number,
                runs_table.c.state,
                runs_table.c.ticket_id,
            )
            .where(runs_table.c.organization_id == self._org)
            .where(runs_table.c.project_id == project_id)
            .where(runs_table.c.commit == sha)
            .order_by(runs_table.c.number)
        ).all()
        return [
            CommitRun(id=str(r.id), number=int(r.number), state=str(r.state), ticket_id=r.ticket_id)
            for r in rows
        ]
