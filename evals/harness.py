"""Real servers on private loopback ports, isolated PostgreSQL schema per run."""

import asyncio
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema
from twiggy_genie import main as genie

from twiggy_commerce.db import Settings
from twiggy_commerce.main import create_app
from twiggy_commerce.seed import seed_catalog
from twiggy_mcp.main import attach_mcp


def migrate(conn):
    config = Config("alembic.ini")
    config.attributes["connection"] = conn
    command.upgrade(config, "head")


@asynccontextmanager
async def serve(app):
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_config=None, access_log=False)
    server = uvicorn.Server(config)
    with config.bind_socket() as sock:
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(20):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Startup failed")
                    await asyncio.sleep(0.02)
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{sock.getsockname()[1]}", timeout=45, trust_env=False
            ) as client:
                yield client
        finally:
            server.should_exit = True
            await task


@asynccontextmanager
async def isolated(catalog, live):
    settings = Settings(enable_eval_token=True, order_step_seconds=120)
    schema = "eval_" + uuid4().hex
    engine = create_async_engine(
        str(settings.database_url), connect_args={"server_settings": {"search_path": schema}}
    )
    previous = genie.Commerce, genie.settings.groq_api_key
    created = False
    try:
        async with engine.begin() as conn:
            await conn.execute(CreateSchema(schema))
            await conn.run_sync(migrate)
            await seed_catalog(conn, *catalog)
        created = True
        api = create_app(settings, engine_factory=lambda _: engine)
        async with serve(attach_mcp(api)) as commerce:
            genie.Commerce = str(commerce.base_url).rstrip("/")
            if not live:
                genie.settings.groq_api_key = None
            async with serve(genie.app) as chat:
                yield commerce, chat
    finally:
        genie.Commerce, genie.settings.groq_api_key = previous
        if created:
            async with engine.begin() as conn:
                await conn.execute(DropSchema(schema, cascade=True))
        await engine.dispose()
