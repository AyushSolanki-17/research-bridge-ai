"""What can be refused about claims and proofs."""

from research_bridge_server.core.exceptions import InputInvalid, NotFound, RefusedByRule


class ClaimNotFound(NotFound):
    """There is no such claim in the person's organization."""


class ProofNotFound(NotFound):
    """There is no such proof in the person's organization."""


class ProofTargetNotFound(NotFound):
    """The paper or run result used as proof does not exist in this project."""


class ProofInvalid(InputInvalid):
    """The proof is missing required fields or exceeds the quote word limit."""


class ClaimChanged(RefusedByRule):
    """The person changed an older version of a claim."""


class UnverifiedAgentNumber(RefusedByRule):
    """A number reported by an agent cannot support a claim without its results file."""


class TargetUsedAsProof(RefusedByRule):
    """A paper or run used as proof cannot be deleted."""
