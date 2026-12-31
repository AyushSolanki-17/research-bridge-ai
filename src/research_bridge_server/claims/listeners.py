"""What claims do when something happens to another record."""

from sqlalchemy import Connection

from research_bridge_server.claims.exceptions import TargetUsedAsProof
from research_bridge_server.claims.models import ProofKind
from research_bridge_server.claims.proof_repository import ProofRepository


def refuse_paper_used_as_proof(connection: Connection, organization_id: str, paper_id: str) -> None:
    """Stop a paper from being deleted while a claim uses it as proof."""
    if ProofRepository(connection, organization_id).is_used(ProofKind.PAPER, paper_id):
        raise TargetUsedAsProof(
            "This paper is used as proof for a claim. Remove the proof before deleting it."
        )
