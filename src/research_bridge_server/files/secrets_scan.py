"""Scans text content for API keys, tokens and passwords before saving."""

import re

from research_bridge_server.files.exceptions import SecretFoundInFile

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("OpenAI API key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    (
        "password or secret assignment",
        re.compile(
            r"(?i)\b(?:password|passwd|api_key|apikey|secret_key|access_token)\s*[:=]\s*['\"]?[^\s'\"]{8,}"
        ),
    ),
)


def scan_for_secrets(content: bytes) -> None:
    """Raise SecretFoundInFile with line number and kind, never the matched value."""
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return
    for line_number, line in enumerate(text.splitlines(), start=1):
        for kind, pattern in _PATTERNS:
            if pattern.search(line):
                raise SecretFoundInFile(line=line_number, kind=kind)
