"""Shared FastAPI dependencies and error handling."""
from __future__ import annotations

from fastapi import Depends, Request
from fastapi.responses import JSONResponse

from ..registry import ShareError
from ..state import AppState


def get_state(request: Request) -> AppState:
    return request.app.state.ls


def require_host(request: Request) -> AppState:
    st = get_state(request)
    if not request.scope["state"].get("is_host"):
        raise ShareError(403, "host_only", "This action is only available on the host device.")
    return st


def client_ip(request: Request) -> str:
    return request.scope["state"].get("ip", "")


def is_host(request: Request) -> bool:
    return bool(request.scope["state"].get("is_host"))


async def share_error_handler(request: Request, exc: ShareError):
    return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=exc.status)


State = Depends(get_state)
Host = Depends(require_host)
