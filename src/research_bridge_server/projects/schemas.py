"""What a person or program sends to add or change a project.

A field that may be left out is absent from the dictionary, which is different from `None`.
"""

from datetime import date
from typing import Annotated, NotRequired, TypedDict

from pydantic import StringConstraints, with_config

from research_bridge_server.core.schemas import STRICT, Name, RequiredText
from research_bridge_server.projects.models import ProjectKind

type ShortName = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,5}$")]
"""Starts the ticket numbers, such as LAB-15. It never changes, because people quote them."""


@with_config(STRICT)
class NewProject(TypedDict):
    """Everything a project needs from the start."""

    name: Name
    short_name: ShortName
    goal: RequiredText
    kind: ProjectKind


@with_config(STRICT)
class ProjectChanges(TypedDict, total=False):
    """Only the fields to change."""

    name: Name
    goal: RequiredText
    kind: ProjectKind
    uses_epics: bool


@with_config(STRICT)
class NewMilestone(TypedDict):
    """A milestone, with or without a date."""

    name: Name
    due_on: NotRequired[date | None]


@with_config(STRICT)
class MilestoneChanges(TypedDict, total=False):
    """Only the fields to change. `due_on: null` removes the date."""

    name: Name
    due_on: date | None
    done: bool


@with_config(STRICT)
class DeleteProject(TypedDict):
    """Confirm deletion by typing the project's short name."""

    short_name: RequiredText
