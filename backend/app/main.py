"""FastAPI application factory."""
from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .api import files, network, server, shares
from .api.deps import share_error_handler
from .registry import ShareError
from .security import SecurityMiddleware
from .state import AppState


def find_static_dir() -> Path | None:
    env = Path(__import__("os").environ.get("LOCALSHARE_STATIC", "")) if __import__("os").environ.get("LOCALSHARE_STATIC") else None
    here = Path(__file__).resolve().parent
    candidates = [env] if env else []
    if getattr(sys, "_MEIPASS", None):
        candidates.append(Path(sys._MEIPASS) / "static")
    candidates += [here / "static", here.parent.parent / "frontend" / "dist"]
    for c in candidates:
        if c and (c / "index.html").is_file():
            return c
    return None


def create_app(data_dir: str | Path | None = None, control_port: int | None = None, static_dir: Path | None = None) -> FastAPI:
    holder: dict = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        st: AppState = holder["state"]
        await st.startup()
        try:
            yield
        finally:
            await st.shutdown()

    app = FastAPI(title="LocalShare", version=__version__, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    state = AppState(app, data_dir, control_port)
    holder["state"] = state
    app.state.ls = state
    app.add_exception_handler(ShareError, share_error_handler)

    @app.exception_handler(StarletteHTTPException)
    async def http_exc(request, exc: StarletteHTTPException):
        return JSONResponse({"error": {"code": f"http_{exc.status_code}", "message": str(exc.detail)}}, status_code=exc.status_code)

    from fastapi.exceptions import RequestValidationError

    @app.exception_handler(RequestValidationError)
    async def validation_exc(request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        return JSONResponse({"error": {"code": "invalid_request", "message": f"{loc}: {first.get('msg', 'invalid')}".strip(": ")}}, status_code=422)

    for r in (server.router, shares.router, files.router, network.router):
        app.include_router(r)

    sdir = static_dir or find_static_dir()
    if sdir:
        if (sdir / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=sdir / "assets"), name="assets")
        index = sdir / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse({"error": {"code": "not_found", "message": "Unknown API route"}}, status_code=404)
            candidate = (sdir / full_path).resolve()
            if full_path and candidate.is_file() and sdir.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(index, headers={"Cache-Control": "no-cache"})

    app.add_middleware(SecurityMiddleware)
    return app
