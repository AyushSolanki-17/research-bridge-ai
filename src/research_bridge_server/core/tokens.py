"""Secrets that a server hands out once, and keeps only as a hash."""

import hashlib
import hmac
import secrets


def new_token() -> str:
    """Return 32 random bytes encoded for URLs and cookies."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest of a token or email key."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(candidate: str, expected_hash: str) -> bool:
    """Compare a candidate token's SHA-256 hash against the stored hash in constant time."""
    return hmac.compare_digest(hash_token(candidate), expected_hash)
