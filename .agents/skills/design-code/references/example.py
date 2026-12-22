"""An example of the code style. In the product, each part is its own file in one folder."""

import logging
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol

logger = logging.getLogger(__name__)


# errors.py


class ReviewError(Exception):
    """A review step was refused. The message is safe to show to a person."""


class ReviewNotFound(ReviewError):
    """There is no review with this ID in the person's organization."""


# models.py: the rules, with no database or HTTP


class ReviewState(StrEnum):
    """The steps of a review, in order."""

    OPEN = "open"
    APPROVED = "approved"


@dataclass(frozen=True, slots=True)
class Review:
    """A request to check one piece of work."""

    id: str
    author: str
    state: ReviewState = ReviewState.OPEN

    def approve(self, reviewer: str) -> "Review":
        """Return the approved review. Raises ReviewError if this person may not approve it."""
        if self.state is ReviewState.APPROVED:
            raise ReviewError(f"Review {self.id} is already approved.")
        if reviewer == self.author:
            raise ReviewError(
                f"{reviewer} wrote review {self.id}, so another person must check it."
            )
        return replace(self, state=ReviewState.APPROVED)


# store.py: a repository. It has a Protocol because tests use one in memory.


class ReviewStore(Protocol):
    """Saves reviews. Every call is limited to one organization."""

    def find(self, organization_id: str, review_id: str) -> Review | None: ...

    def save(self, organization_id: str, review: Review) -> None: ...


class MemoryReviewStore:
    """Keeps reviews in memory, for tests."""

    def __init__(self) -> None:
        self._reviews: dict[tuple[str, str], Review] = {}

    def find(self, organization_id: str, review_id: str) -> Review | None:
        return self._reviews.get((organization_id, review_id))

    def save(self, organization_id: str, review: Review) -> None:
        self._reviews[organization_id, review.id] = review


# service.py: the use case. Web routes and MCP tools both call it.


class ReviewService:
    """What people can do with reviews."""

    def __init__(self, store: ReviewStore) -> None:
        self._store = store

    def approve(self, organization_id: str, review_id: str, reviewer: str) -> Review:
        """Approve a review. Raises ReviewNotFound or ReviewError."""
        review = self._store.find(organization_id, review_id)
        if review is None:
            raise ReviewNotFound(f"There is no review {review_id}.")

        approved = review.approve(reviewer)
        self._store.save(organization_id, approved)
        logger.info("review approved", extra={"review_id": review_id})
        return approved
