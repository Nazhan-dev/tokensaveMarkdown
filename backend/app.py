"""FastAPI application entry point."""

from __future__ import annotations

import os
import threading
import webbrowser
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api.routes import router
from .core.config import DEFAULT_PORT, ensure_app_dirs

def _frontend_dir() -> Path:
    override = os.environ.get("TOKENSAVE_FRONTEND_DIR")
    if override:
        return Path(override).expanduser().resolve()
    # Packaged layout: backend/frontend ships as package data inside the wheel.
    packaged = Path(__file__).resolve().parent / "frontend"
    if packaged.exists():
        return packaged
    # Source-tree fallback if the app is ever run from a checkout layout where
    # the assets sit next to the backend package.
    return Path(__file__).resolve().parents[1] / "frontend"


FRONTEND_DIR = _frontend_dir()


def create_app() -> FastAPI:
    ensure_app_dirs()

    app = FastAPI(
        title="TokenSave Markdown",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.include_router(router)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self'; "
            "img-src 'self' data: blob:; "
            "font-src 'self' data:; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'",
        )
        return response

    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app()


def run() -> None:
    port = int(os.environ.get("TOKENSAVE_PORT", DEFAULT_PORT))
    url = f"http://127.0.0.1:{port}"

    if os.environ.get("TOKENSAVE_NO_BROWSER") != "1":
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    import uvicorn

    print(f"TokenSave Markdown {__version__} -> {url}")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    run()
