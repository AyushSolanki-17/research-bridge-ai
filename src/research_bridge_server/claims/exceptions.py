"""What can be refused about claims and proofs."""

from research_bridge_server.core.exceptions import ConflictError, InvalidInputError, NotFoundError


class ClaimNotFound(NotFoundError):
    """There is no such claim in the person's organization."""


class ProofNotFound(NotFoundError):
    """There is no such proof in the person's organization."""


class ProofTargetNotFound(NotFoundError):
    """The paper or run result used as proof does not exist in this project."""


class ProofInvalid(InvalidInputError):
    """The proof is missing required fields or exceeds the quote word limit."""


class ClaimChanged(ConflictError):
    """The person changed an older version of a claim."""


class UnverifiedAgentNumber(ConflictError):
    """A number reported by an agent cannot support a claim without its results file."""


class TargetUsedAsProof(ConflictError):
    """A paper or run used as proof cannot be deleted."""
