"""Reads the one file that a request carries."""

from email import policy
from email.parser import BytesParser

from research_bridge_server.run_ingestion.exceptions import FileUnusable


def read_uploaded_file(content_type: str, body: bytes, name: str) -> tuple[str, bytes]:
    """Return the file's name and bytes, from a form or from the plain body.

    Raises:
        FileUnusable: the form has no file, or a plain body has no name.
    """
    if content_type.lower().startswith("multipart/form-data"):
        uploaded = _extract_multipart_file(content_type, body)
        if uploaded is None:
            raise FileUnusable("Include one file in the multipart request.")
        return uploaded
    if not name.strip():
        raise FileUnusable("Include the filename query parameter or X-Filename header.")
    return name.strip(), body


def _extract_multipart_file(content_type: str, body: bytes) -> tuple[str, bytes] | None:
    raw = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1") + body
    message = BytesParser(policy=policy.default).parsebytes(raw)
    if not message.is_multipart():
        return None
    for part in message.iter_parts():
        filename = part.get_filename()
        if filename:
            payload = part.get_payload(decode=True)
            if isinstance(payload, bytes):
                return filename, payload
    return None
