"""Gives routes and other areas the service of this folder."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, RequestTransaction
from research_bridge_server.run_scoring.service import ScoringService


def _scoring(transaction: RequestTransaction, person: CurrentPerson) -> ScoringService:
    return ScoringService(transaction, person.organization_id)


type Scoring = Annotated[ScoringService, Depends(_scoring)]
