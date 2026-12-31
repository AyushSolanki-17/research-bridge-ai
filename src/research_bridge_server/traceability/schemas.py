"""Requests and responses of traceability."""

from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT, OptionalText, RequiredText
from research_bridge_server.traceability.models import (
    Link,
    LinkGroup,
    RecordKind,
    TraceStep,
)


@with_config(STRICT)
class CreateLinkRequest(TypedDict):
    """A new link between two records in one project."""

    from_kind: RecordKind
    from_id: RequiredText
    to_kind: RecordKind
    to_id: RequiredText
    meaning: NotRequired[OptionalText]


class LinkResponse(BaseModel):
    """A link as a caller gets it."""

    id: str
    project_id: str
    from_kind: RecordKind
    from_id: str
    to_kind: RecordKind
    to_id: str
    meaning: str

    @classmethod
    def of(cls, link: Link) -> "LinkResponse":
        """Build the answer for a link."""
        return cls(
            id=link.id,
            project_id=link.project_id,
            from_kind=link.from_kind,
            from_id=link.from_id,
            to_kind=link.to_kind,
            to_id=link.to_id,
            meaning=link.meaning,
        )


class LinkItemResponse(BaseModel):
    """One linked record inside a group."""

    link_id: str | None
    id: str
    title: str
    state: str | None
    direction: str


class LinkGroupResponse(BaseModel):
    """A group of linked records sharing one kind."""

    kind: RecordKind
    items: list[LinkItemResponse]

    @classmethod
    def of(cls, group: LinkGroup) -> "LinkGroupResponse":
        """Build the answer for one group."""
        return cls(
            kind=group.kind,
            items=[
                LinkItemResponse(
                    link_id=item.link_id,
                    id=item.id,
                    title=item.title,
                    state=item.state,
                    direction=item.direction,
                )
                for item in group.items
            ],
        )


class LinksResponse(BaseModel):
    """All records linked to one record, grouped by kind."""

    groups: list[LinkGroupResponse]


class TraceItemResponse(BaseModel):
    """One record at a step in a trace."""

    id: str
    kind: str
    title: str
    state: str | None
    extended: bool


class TraceStepResponse(BaseModel):
    """One step in a trace."""

    step: str
    status: str
    items: list[TraceItemResponse]

    @classmethod
    def of(cls, step: TraceStep) -> "TraceStepResponse":
        """Build the answer for one trace step."""
        return cls(
            step=step.step,
            status=step.status,
            items=[
                TraceItemResponse(
                    id=item.id,
                    kind=item.kind,
                    title=item.title,
                    state=item.state,
                    extended=item.extended,
                )
                for item in step.items
            ],
        )


class TraceResponse(BaseModel):
    """The full trace from a record through the research chain."""

    steps: list[TraceStepResponse]
