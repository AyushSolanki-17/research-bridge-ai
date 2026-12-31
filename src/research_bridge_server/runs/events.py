"""What runs tell other areas. A listener works in the same transaction."""

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Connection


@dataclass(frozen=True, slots=True)
class RunReceived:
    """A script sent a run and named the agent task that it belongs to."""

    organization_id: str
    project_id: str
    task_id: str
    run_id: str


type RunListener = Callable[[Connection, RunReceived], None]
