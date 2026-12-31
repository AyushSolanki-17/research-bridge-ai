"""What links do when something happens to another record."""

from sqlalchemy import Connection

from research_bridge_server.traceability.exceptions import RecordHasLinks
from research_bridge_server.traceability.models import RecordKind
from research_bridge_server.traceability.repository import LinkRepository


def refuse_linked_paper(connection: Connection, organization_id: str, paper_id: str) -> None:
    """Stop a paper from being deleted while it is linked to other records."""
    if LinkRepository(connection, organization_id).has_links_for(RecordKind.PAPER, paper_id):
        raise RecordHasLinks(
            "This paper is linked to other records. Remove its links before deleting it."
        )
