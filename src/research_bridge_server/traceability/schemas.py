"""What a person or program sends to create a link."""

from typing import NotRequired, TypedDict

from pydantic import with_config

from research_bridge_server.core.schemas import STRICT, OptionalText, RequiredText
from research_bridge_server.traceability.models import RecordKind


@with_config(STRICT)
class NewLink(TypedDict):
    """A new link between two records in one project."""

    from_kind: RecordKind
    from_id: RequiredText
    to_kind: RecordKind
    to_id: RequiredText
    meaning: NotRequired[OptionalText]
