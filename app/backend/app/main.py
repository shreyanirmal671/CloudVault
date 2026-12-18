"""FastAPI application factory.

Run locally:  uvicorn app.main:create_app --factory --reload
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__
from .auth import DEV_USER_HEADER, Authenticator
from .config import Settings, get_settings
from .logging_config import configure_logging, request_id_var
from .routes import files, health, shares
from .services import Services, build_services

log = logging.getLogger("cloudvault")

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SHARE_TOKEN_IN_PATH = re.compile(r"^/api/s/[^/]+")


class RequestContextMiddleware:
    """Request id, access log, security headers and a generic 500 for unhandled errors."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        incoming = headers.get(REQUEST_ID_HEADER.lower(), "")
        request_id = incoming if _VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                extra = [
                    (REQUEST_ID_HEADER.encode(), request_id.encode()),
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                ]
                message["headers"] = list(message.get("headers", [])) + extra
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            log.exception("unhandled error")
            if response_started:
                raise
            body = json.dumps({"detail": "Internal server error"}).encode()
            await send_wrapper(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
        finally:
            # Share tokens are secrets: never write them to the logs.
            path = _SHARE_TOKEN_IN_PATH.sub("/api/s/{token}", scope.get("path", ""))
            log.info(
                "request",
                extra={
                    "method": scope.get("method"),
                    "path": path,
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            request_id_var.reset(token)


def create_app(
    settings: Settings | None = None,
    *,
    services: Services | None = None,
    authenticator: Authenticator | None = None,
) -> FastAPI:
    configure_logging()
    settings = settings or get_settings()
    services = services or build_services(settings)

    app = FastAPI(
        title="CloudVault API",
        version=__version__,
        description="Upload files and share them with links that expire.",
    )
    app.state.settings = settings
    app.state.services = services
    app.state.authenticator = authenticator or Authenticator(settings)

    app.include_router(health.router)
    app.include_router(files.router)
    app.include_router(shares.router)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", DEV_USER_HEADER, REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
        max_age=600,
    )
    app.add_middleware(RequestContextMiddleware)

    log.info(
        "CloudVault API started",
        extra={"storage_backend": settings.storage_backend, "auth_mode": settings.auth_mode},
    )
    return app
