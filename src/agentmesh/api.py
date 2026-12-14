"""Local HTTP API and dashboard over a Router. Loopback only; agent-supplied strings are untrusted."""

from pathlib import Path
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints, ValidationError

from .router import Router

# shortcut: assumes a source checkout (editable install); package web/ if a wheel is ever shipped.
WEB_DIR = Path(__file__).resolve().parents[2] / "web"
MAX_TASK = 1000
MAX_BODY = 16_384  # bytes; room for MAX_TASK fully \u-escaped characters
MAX_TRACES = 50


class TaskIn(BaseModel):
    task: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TASK)]


def create_app(router: Router, http: httpx.AsyncClient) -> FastAPI:
    """Every endpoint is async: the registry's SQLite connection stays on the thread that opened it."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)  # the docs pages load from a CDN

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    # Refuses other Host headers, so a DNS-rebound page cannot read or post.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/api/agents")
    async def agents():
        reliability = router.reliability()
        return [
            {"id": e.id, "protocol": e.protocol, "name": e.name, "description": e.description,
             "url": e.url, "reliability": reliability[e.id]}
            for e in router.registry.entries()
        ]

    @app.get("/api/traces")
    async def traces():
        """The latest traces, oldest first."""
        return router.traces()[-MAX_TRACES:]

    @app.post("/api/tasks")
    async def submit(request: Request):
        # Exactly JSON: a cross-site page cannot send this type without a preflight, which we never grant.
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "send application/json")
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY:
                raise HTTPException(413, "request body too large")
        try:
            task = TaskIn.model_validate_json(body).task
        except ValidationError:
            raise HTTPException(422, f'expected {{"task": "..."}} with 1 to {MAX_TASK} characters') from None
        if not router.registry.entries():
            raise HTTPException(409, "no agents registered: register one before routing a task")
        return await router.route(task, http)

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True))  # last, so /api wins
    return app
