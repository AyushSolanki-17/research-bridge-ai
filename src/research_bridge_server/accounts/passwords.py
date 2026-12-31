"""Password hashing and random token helpers using Argon2id and SHA-256."""

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from research_bridge_server.core.exceptions import InputInvalid

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 200

_HASHER = PasswordHasher()


def check_password_length(password: str) -> None:
    """Ensure a password has an allowed length without demanding special characters."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InputInvalid(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise InputInvalid(f"Password must be at most {MAX_PASSWORD_LENGTH} characters long.")


def hash_password(password: str) -> str:
    """Hash a password with Argon2id using the library's defaults."""
    return _HASHER.hash(password)


# Computed once so that an unknown email still pays the same Argon2id verification cost.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(24))


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a password against an Argon2id hash."""
    try:
        return _HASHER.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password(password: str) -> None:
    """Spend the same time as a real check when no account matches the email."""
    verify_password(_DUMMY_HASH, password)


def new_token() -> str:
    """Return 32 random bytes encoded for URLs and cookies."""
    return secrets.token_urlsafe(32)


def new_setup_code() -> str:
    """Return a short one-time setup code to print in the server terminal."""
    return secrets.token_urlsafe(18)


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest of a token or email key."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(candidate: str, expected_hash: str) -> bool:
    """Compare a candidate token's SHA-256 hash against the stored hash in constant time."""
    return hmac.compare_digest(hash_token(candidate), expected_hash)
