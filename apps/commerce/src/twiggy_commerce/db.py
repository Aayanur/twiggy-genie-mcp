"""Database configuration shared by FastAPI, Alembic and the seed command."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from pydantic import Field, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: PostgresDsn
    token_ttl_minutes: int = Field(default=1440, gt=0, le=43200)
    enable_eval_token: bool = False
    order_step_seconds: float = Field(default=15, ge=0.1, le=86400)


def make_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(str(settings.database_url), pool_pre_ping=True)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session


DB = Annotated[AsyncSession, Depends(get_session)]
