"""Script key models, hashing, and rate/size limits."""

import hashlib
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime

KEY_PREFIX = "rb_"
KEY_RANDOM_BYTES = 32
DEFAULT_KEY_DAYS = 90
LAST_FOUR_LENGTH = 4
MAX_KEY_NAME_LENGTH = 100

RECEIVING_PATH = "/api/otlp/v1/logs"
MAX_REQUESTS_PER_MINUTE = 600
MAX_REQUEST_BYTES = 5 * 1024 * 1024
MAX_EVENTS_PER_RUN = 2_000_000
WINDOW_SECONDS = 60.0


def generate_secret() -> str:
    """Create a new script key starting with rb_ and 32 random URL-safe bytes."""
    return f"{KEY_PREFIX}{secrets.token_urlsafe(KEY_RANDOM_BYTES)}"


def hash_key(secret: str) -> str:
    """Return the SHA-256 hex digest of a script key."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def is_script_key_header(authorization: str | None) -> bool:
    """Return True if an Authorization header holds a Bearer token."""
    if not authorization:
        return False
    return authorization.strip().lower().startswith("bearer ")


def extract_bearer_token(authorization: str | None) -> str | None:
    """Return the raw Bearer token from an Authorization header, or None."""
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":  # noqa: PLR2004
        return None
    token = parts[1].strip()
    return token or None


@dataclass(frozen=True, slots=True)
class ScriptKey:
    """A saved script key without its secret."""

    id: str
    organization_id: str
    project_id: str
    name: str
    last_four: str
    made_by: str
    made_at: datetime
    ends_on: date
    last_used_at: datetime | None
    last_used_from: str | None
    cancelled_at: datetime | None = None

    def is_active(self, today: date) -> bool:
        """Return True if the key has not been cancelled or ended."""
        return self.cancelled_at is None and self.ends_on >= today


@dataclass(frozen=True, slots=True)
class CreatedScriptKey:
    """A newly created script key together with its one-time secret."""

    key: ScriptKey
    secret: str


class KeyRateLimiter:
    """In-memory sliding-window request limiter per script key (600 per minute)."""

    def __init__(
        self,
        max_requests: int = MAX_REQUESTS_PER_MINUTE,
        window_seconds: float = WINDOW_SECONDS,
    ) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, bucket_id: str, now_monotonic: float | None = None) -> bool:
        """Record one request and return True if within the rate limit."""
        now = time.monotonic() if now_monotonic is None else now_monotonic
        cutoff = now - self._window_seconds
        with self._lock:
            bucket = self._buckets.setdefault(bucket_id, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                return False
            bucket.append(now)
            return True

    def reset(self) -> None:
        """Clear all recorded request timestamps."""
        with self._lock:
            self._buckets.clear()
