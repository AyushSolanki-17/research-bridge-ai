"""Requests and responses for templates and guidelines."""

from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT
from research_bridge_server.templates.models import Guideline, Template


@with_config(STRICT)
class CreateTemplateRequest(TypedDict):
    """Create a template."""

    name: str
    kind: str
    text: str
    must_have: NotRequired[list[str]]
    lives_in: NotRequired[str]


@with_config(STRICT)
class UpdateTemplateRequest(TypedDict, total=False):
    """Update fields of a template."""

    name: str
    kind: str
    text: str
    must_have: list[str]
    lives_in: str


@with_config(STRICT)
class CreateGuidelineRequest(TypedDict):
    """Create a guideline."""

    name: str
    text: str
    given_when: NotRequired[str]


@with_config(STRICT)
class UpdateGuidelineRequest(TypedDict, total=False):
    """Update fields of a guideline."""

    name: str
    text: str
    given_when: str


class TemplateResponse(BaseModel):
    """A template as returned by the API."""

    id: str
    name: str
    kind: str
    text: str
    must_have: list[str]
    used: int
    lives_in: str

    @classmethod
    def of(cls, item: Template) -> "TemplateResponse":
        """Build from domain model."""
        return cls(
            id=item.id,
            name=item.name,
            kind=item.kind,
            text=item.text,
            must_have=list(item.must_have),
            used=item.used,
            lives_in=item.lives_in,
        )


class GuidelineResponse(BaseModel):
    """A guideline as returned by the API."""

    id: str
    name: str
    text: str
    given_when: str

    @classmethod
    def of(cls, item: Guideline) -> "GuidelineResponse":
        """Build from domain model."""
        return cls(
            id=item.id,
            name=item.name,
            text=item.text,
            given_when=item.given_when,
        )
