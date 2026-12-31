"""The web addresses that show whether the server works."""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version

from fastapi import APIRouter, Depends, Request
from sqlalchemy import literal, select

from research_bridge_server.core.config import AppMode
from research_bridge_server.core.dependencies import RequestTransaction
from research_bridge_server.core.identity import current_person

router = APIRouter(prefix="/api", tags=["status"])


@router.get("/health", dependencies=[Depends(current_person)])
def health(transaction: RequestTransaction) -> dict[str, str]:
    """Shows that the server and its database answer."""
    transaction.execute(select(literal(1)))
    return {"status": "ok", "database": "ok"}


@router.get("/reachable")
def reachable(request: Request) -> dict[str, str | bool]:
    """Public check showing whether the server answers and requires sign-in."""
    return {
        "name": "Research Bridge",
        "version": _app_version(),
        "needs_sign_in": request.app.state.mode == AppMode.SERVER,
    }


def _app_version() -> str:
    try:
        return package_version("research-bridge-server")
    except PackageNotFoundError:
        return "0.2.0"
