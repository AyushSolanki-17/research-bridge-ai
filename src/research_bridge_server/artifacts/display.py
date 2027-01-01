"""Safe sandboxed display tokens and headers for agent-made pages."""

import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

VIEW_TOKEN_TTL = timedelta(minutes=5)
DEFAULT_PERSONAL_ARTIFACTS_URL = "http://127.0.0.1:8001"


@dataclass(frozen=True, slots=True)
class ViewGrant:
    """One short-lived token granting view access to a single artifact version."""

    token: str
    organization_id: str
    artifact_id: str
    version_number: int
    person_id: str
    expires_at: datetime


class ViewTokenStore:
    """Thread-safe in-memory store for 5-minute artifact view tokens."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._grants: dict[str, ViewGrant] = {}

    def issue(
        self,
        organization_id: str,
        artifact_id: str,
        version_number: int,
        person_id: str,
        now: datetime,
    ) -> ViewGrant:
        """Create a random token valid for 5 minutes."""
        token = secrets.token_urlsafe(32)
        grant = ViewGrant(
            token=token,
            organization_id=organization_id,
            artifact_id=artifact_id,
            version_number=version_number,
            person_id=person_id,
            expires_at=now + VIEW_TOKEN_TTL,
        )
        with self._lock:
            self._purge_expired(now)
            self._grants[token] = grant
        return grant

    def get(self, token: str, now: datetime) -> ViewGrant | None:
        """Return a valid unexpired grant, or None."""
        with self._lock:
            self._purge_expired(now)
            grant = self._grants.get(token)
            if grant is None or grant.expires_at <= now:
                return None
            return grant

    def _purge_expired(self, now: datetime) -> None:
        expired = [tok for tok, grant in self._grants.items() if grant.expires_at <= now]
        for tok in expired:
            del self._grants[tok]


def safe_display_headers(app_origin: str) -> dict[str, str]:
    """Return strict sandboxing headers isolating agent-made content."""
    csp = (
        "sandbox allow-scripts; "
        "default-src 'none'; "
        "script-src 'unsafe-inline'; "
        "style-src 'unsafe-inline'; "
        "img-src data:; "
        "font-src data:; "
        "connect-src 'none'; "
        "form-action 'none'; "
        f"frame-ancestors {app_origin}"
    )
    return {
        "Content-Security-Policy": csp,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }


def content_type_for_display(media_type: str) -> str:
    """Send Markdown as plain text; keep SVG/HTML inside the sandboxed frame."""
    base = media_type.split(";", 1)[0].strip().lower()
    if base == "text/markdown":
        return "text/plain; charset=utf-8"
    return base or "text/plain; charset=utf-8"
