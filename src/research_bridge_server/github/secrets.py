"""Encrypts and decrypts stored GitHub tokens using SECRETS_KEY."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from research_bridge_server.core.exceptions import InvalidInputError


def _fernet(secrets_key: str) -> Fernet:
    cleaned = secrets_key.strip()
    if not cleaned:
        raise InvalidInputError(
            "SECRETS_KEY must be set before storing a GitHub token. "
            "Set SECRETS_KEY in the server environment and try again."
        )
    digest = hashlib.sha256(cleaned.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_token(token: str, secrets_key: str) -> str:
    """Encrypt a token for storage."""
    return _fernet(secrets_key).encrypt(token.encode("utf-8")).decode("ascii")


def decrypt_token(encrypted: str | None, secrets_key: str) -> str | None:
    """Decrypt a stored token, or return None if absent or unreadable."""
    if not encrypted:
        return None
    if not secrets_key.strip():
        return None
    try:
        return _fernet(secrets_key).decrypt(encrypted.encode("ascii")).decode("utf-8")
    except InvalidToken:
        return None
