"""What a person or an agent may send as the name, text or content of an artifact."""

import base64
import binascii

from research_bridge_server.artifacts.builder import ContentInput
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.files.secrets_scan import scan_for_secrets

_MAX_NAME_LENGTH = 200


def check_name(name: str) -> None:
    """Refuse a name that is too long, not text, or holds a key."""
    if len(name) > _MAX_NAME_LENGTH:
        raise InvalidInputError(f"A name has at most {_MAX_NAME_LENGTH} characters.")
    check_text(name)


def check_text(value: str) -> None:
    """Refuse text that cannot be saved or that holds a key."""
    if not value:
        return
    try:
        encoded = value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise InvalidInputError("Text contains invalid Unicode characters.") from error
    scan_for_secrets(encoded)


def decode_content(data: ContentInput) -> bytes:
    """Return the bytes of the text or Base64 content."""
    if data.content_base64 is not None:
        try:
            return base64.b64decode(data.content_base64, validate=True)
        except (binascii.Error, ValueError) as error:
            raise InvalidInputError("content_base64 is not valid base64 data.") from error
    try:
        return data.content.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise InvalidInputError("Content contains invalid Unicode characters.") from error
