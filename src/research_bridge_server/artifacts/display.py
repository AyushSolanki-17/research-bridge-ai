"""Safe sandboxed display tokens and headers for agent-made pages."""

import html
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

VIEW_TOKEN_TTL = timedelta(minutes=5)
_PAGE_TYPES = ("text/html", "image/svg+xml")
_FRAME_STYLE = "html,body,iframe{margin:0;border:0;width:100%;height:100%;display:block}"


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
    """Return strict sandboxing headers isolating agent-made content (scripts & WebRTC blocked)."""
    csp = (
        "sandbox; "
        "default-src 'none'; "
        "script-src 'none'; "
        "style-src 'unsafe-inline'; "
        "img-src data:; "
        "font-src data:; "
        "connect-src 'none'; "
        "form-action 'none'; "
        f"frame-ancestors {app_origin}"
    )
    return {
        "Content-Security-Policy": csp,
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }


def content_type_for_display(media_type: str) -> str:
    """Send Markdown as plain text; keep SVG/HTML inside the sandboxed frame."""
    base = media_type.split(";", 1)[0].strip().lower()
    if base == "text/markdown":
        return "text/plain; charset=utf-8"
    return base or "text/plain; charset=utf-8"


def page_for_display(content: bytes, media_type: str) -> tuple[bytes, str]:
    """Return what to send and its type. A page that can run goes inside an inner frame.

    A sandboxed page may still send itself to another site. Inside an inner frame the outer
    page's policy refuses that, so nothing the page holds leaves this computer.
    """
    shown_as = content_type_for_display(media_type)
    if shown_as not in _PAGE_TYPES:
        return content, shown_as
    inner = html.escape(content.decode("utf-8", errors="replace"))
    outer = (
        f'<!doctype html><meta charset="utf-8"><style>{_FRAME_STYLE}</style>'
        f'<iframe sandbox="" srcdoc="{inner}"></iframe>'
    )
    return outer.encode(), "text/html; charset=utf-8"
