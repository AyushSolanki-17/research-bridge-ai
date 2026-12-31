"""Gives routes and other areas the service of this folder."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.comments.service import CommentService
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction


def _comments(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime
) -> CommentService:
    return CommentService(transaction, person, now)


type Comments = Annotated[CommentService, Depends(_comments)]
