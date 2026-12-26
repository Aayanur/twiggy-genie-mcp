"""Serve the static Next.js build, Genie, MCP and Commerce on one port."""

import asyncio
import os
import subprocess
import sys

import uvicorn
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.engine import make_url

from twiggy_commerce.db import make_engine
from twiggy_commerce.main import create_app
from twiggy_commerce.models import Dish
from twiggy_commerce.seed import DEFAULT_ZIP, fetch_archive, read_catalog, seed_catalog
from twiggy_mcp.main import ServerSettings, attach_mcp


def database_url(value):
    """Accept Neon's direct connection URI and require authenticated TLS remotely."""
    url = make_url(value)
    if url.drivername not in {"postgres", "postgresql", "postgresql+asyncpg"}:
        raise ValueError("Expected a PostgreSQL database URL")
    url = url.set(drivername="postgresql+asyncpg")
    if url.host not in {"127.0.0.1", "localhost", "::1"}:
        url = url.difference_update_query(["sslmode", "channel_binding"])
        url = url.update_query_dict({"ssl": "verify-full"})
    return url.render_as_string(hide_password=False)


async def initialize(settings):
    engine = make_engine(settings)
    try:
        async with engine.begin() as conn:
            if await conn.scalar(select(Dish.id).limit(1)) is None:
                await seed_catalog(conn, *read_catalog(fetch_archive(DEFAULT_ZIP), "json"))
    finally:
        await engine.dispose()


def application(settings, port):
    from twiggy_genie import main as genie

    genie.Commerce = f"http://127.0.0.1:{port}"
    api = create_app(settings)
    api.include_router(genie.app.router)

    @api.get("/ready")
    async def ready():
        # Frequent platform checks must not keep the serverless database awake.
        return {"status": "ready"}

    api.mount("/", StaticFiles(directory="apps/web/out", html=True))
    return attach_mcp(api, settings.mcp_public_origin)


if __name__ == "__main__":
    os.environ["DATABASE_URL"] = database_url(os.environ["DATABASE_URL"])
    if hostname := os.getenv("RENDER_EXTERNAL_HOSTNAME"):
        os.environ["MCP_PUBLIC_ORIGIN"] = "https://" + hostname
    port = int(os.getenv("PORT", "10000"))
    settings = ServerSettings()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    asyncio.run(initialize(settings))
    uvicorn.run(application(settings, port), host="0.0.0.0", port=port)
