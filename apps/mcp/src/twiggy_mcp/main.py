"""Serve the Commerce API and the authenticated MCP endpoint in one process."""

from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl, field_validator
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.types import Receive, Scope, Send

from twiggy_commerce.db import Settings
from twiggy_commerce.main import create_app as create_commerce

from .tools import build_server


class ServerSettings(Settings):
    mcp_public_origin: AnyHttpUrl | None = None

    @field_validator("mcp_public_origin")
    @classmethod
    def check_origin(cls, url: AnyHttpUrl | None) -> AnyHttpUrl | None:
        if url is not None and (
            url.scheme != "https"
            or url.username
            or url.password
            or url.path != "/"
            or url.query is not None
            or url.fragment is not None
            or "*" in str(url)
        ):
            raise ValueError("MCP_PUBLIC_ORIGIN must be a single HTTPS origin without a path")
        return url


def security(origin: AnyHttpUrl | None) -> TransportSecuritySettings:
    hosts = [name + port for name in ("localhost", "127.0.0.1", "[::1]") for port in ("", ":*")]
    origins = [f"http://{host}" for host in hosts]
    if origin:
        hosts.append(urlsplit(str(origin)).netloc)
        origins.append(str(origin).rstrip("/"))
    return TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)


class Gateway:
    def __init__(self, api: FastAPI):
        self.api = api

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Authenticate even initialize and tools/list. No shared user or session state.
        values = Headers(scope=scope).getlist("authorization")
        unauthorized = JSONResponse(
            {"detail": "Invalid or expired token"},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
        )
        if len(values) != 1 or not values[0].isascii():
            await unauthorized(scope, receive, send)
            return

        # ASGITransport calls FastAPI in-process. Only this request can use its credentials.
        async with AsyncClient(
            transport=ASGITransport(app=self.api, raise_app_exceptions=False),
            base_url="http://commerce",
            headers={"Authorization": values[0]},
            trust_env=False,
        ) as commerce:
            check = await commerce.get("/api/me")
            if check.status_code == 401:
                await unauthorized(scope, receive, send)
                return
            if not check.is_success:
                await JSONResponse({"detail": "Commerce unavailable"}, 503)(scope, receive, send)
                return
            await scope["app"].state.mcp(scope | {"twiggy.commerce": commerce}, receive, send)


def attach_mcp(api: FastAPI, origin: AnyHttpUrl | None = None) -> Starlette:
    @asynccontextmanager
    async def lifespan(app: Starlette):
        server = build_server()
        app.state.mcp = server.streamable_http_app(
            stateless_http=True, json_response=True, transport_security=security(origin)
        )
        async with api.router.lifespan_context(api), server.session_manager.run():
            yield

    return Starlette(routes=[Route("/mcp", Gateway(api)), Mount("/", app=api)], lifespan=lifespan)


def create_app() -> Starlette:
    settings = ServerSettings()
    return attach_mcp(create_commerce(settings), settings.mcp_public_origin)
