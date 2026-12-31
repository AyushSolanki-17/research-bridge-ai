"""The shape of one record folder. In the product, each part below is its own file."""

import logging
from dataclasses import dataclass, replace
from enum import StrEnum

from sqlalchemy import Column, Connection, MetaData, Table, Text, select, update

logger = logging.getLogger(__name__)

# database/tables/reviews.py

reviews = Table(
    "reviews",
    MetaData(),
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("author", Text, nullable=False),
    Column("state", Text, nullable=False),
)


# reviews/exceptions.py: in the product these inherit from the shared kinds


class ReviewNotFound(Exception):
    """There is no such review in the person's organization."""


class ReviewRefused(Exception):
    """The review may not take this step now."""


# reviews/models.py


class ReviewState(StrEnum):
    """The steps of a review, in order."""

    OPEN = "open"
    APPROVED = "approved"


@dataclass(frozen=True, slots=True)
class Review:
    """A request to check one piece of work."""

    id: str
    author: str
    state: ReviewState

    def approve(self, reviewer: str) -> "Review":
        """Return the approved review.

        Raises:
            ReviewRefused: it is approved already, or the reviewer wrote it.
        """
        if self.state is ReviewState.APPROVED:
            raise ReviewRefused("This review is already approved.")
        if reviewer == self.author:
            raise ReviewRefused("Another person must check your work.")
        return replace(self, state=ReviewState.APPROVED)


# reviews/repository.py


class ReviewRepository:
    """Repository of reviews, limited to one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def find(self, review_id: str) -> Review | None:
        """Return the review, or None if this organization has none."""
        row = self._connection.execute(
            select(reviews)
            .where(reviews.c.organization_id == self._organization_id)
            .where(reviews.c.id == review_id)
        ).one_or_none()
        return Review(row.id, row.author, ReviewState(row.state)) if row else None

    def save(self, review: Review) -> None:
        """Save the state of an existing review."""
        self._connection.execute(
            update(reviews)
            .where(reviews.c.organization_id == self._organization_id)
            .where(reviews.c.id == review.id)
            .values(state=review.state)
        )


# reviews/service.py: router.py and tools.py both call it


class ReviewService:
    """What a person or an agent can do with reviews."""

    def __init__(self, repository: ReviewRepository) -> None:
        self._reviews = repository

    def approve(self, review_id: str, reviewer: str) -> Review:
        """Approve a review.

        Raises:
            ReviewNotFound: no such review in this organization.
            ReviewRefused: this person may not approve it now.
        """
        review = self._reviews.find(review_id)
        if review is None:
            raise ReviewNotFound("There is no such review. Check the ID.")

        approved = review.approve(reviewer)
        self._reviews.save(approved)
        logger.info("review.approved", extra={"review_id": review_id})
        return approved
