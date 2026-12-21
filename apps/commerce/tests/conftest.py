"""Real PostgreSQL migrations in a private schema, rolled back after each test."""

from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from twiggy_commerce.db import Settings, make_engine
from twiggy_commerce.main import create_app
from twiggy_commerce.seed import DEFAULT_ZIP, fetch_archive, read_catalog, seed_catalog


def migrate(connection):
    cfg = Config("alembic.ini")
    cfg.attributes["connection"] = connection
    command.upgrade(cfg, "head")


@pytest.fixture
async def db():
    engine = make_engine(Settings())
    try:
        async with engine.connect() as conn:
            transaction = await conn.begin()
            try:
                schema = f"test_{uuid4().hex}"
                await conn.execute(text(f"CREATE SCHEMA {schema}"))
                await conn.execute(text(f"SET LOCAL search_path TO {schema}"))
                await conn.run_sync(migrate)
                yield conn
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.fixture
async def client(db):
    app = create_app(Settings(enable_eval_token=True))
    # Each request may commit its own savepoint within the test transaction.
    app.state.sessions = async_sessionmaker(
        db, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


@pytest.fixture(scope="session")
def archive():
    return fetch_archive(DEFAULT_ZIP)


@pytest.fixture(scope="session")
def catalog(archive):
    return read_catalog(archive, "json")


@pytest.fixture
async def seeded(db, catalog):
    await seed_catalog(db, *catalog)


@pytest.fixture
async def authorize(client):
    async def issue(**preferences):
        profile = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500}
        response = await client.post("/api/eval/token", json=profile | preferences)
        assert response.status_code == 200
        assert set(response.json()) == {"token"}
        assert response.headers["cache-control"] == "no-store"
        return {"Authorization": "Bearer " + response.json()["token"]}

    return issue
