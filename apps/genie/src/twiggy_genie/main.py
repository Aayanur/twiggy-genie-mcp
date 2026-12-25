"""Streaming chat endpoint. Tokens stay on the first-party HTTP path."""

import asyncio
import json
import time
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Annotated

import httpx
import httpx2
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from groq import AsyncGroq
from mcp import Client
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from .agent import Conversation, build_agent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    groq_api_key: SecretStr | None = None
    groq_model: str = "llama-3.3-70b-versatile"


class Bearer(httpx2.Auth):
    def __init__(self, token):
        self.token = token

    def auth_flow(self, request):
        request.headers["Authorization"] = "Bearer " + self.token
        yield request


class Turn(BaseModel):
    text: str = Field(min_length=1, max_length=600, pattern=r"\S")
    challenge: str | None = Field(default=None, max_length=36)


@dataclass
class Room:
    conversation: Conversation = field(default_factory=Conversation)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last: float = field(default_factory=time.monotonic)


app = FastAPI(title="Twiggy Genie")
settings = Settings()
rooms: dict[str, Room] = {}
Commerce = "http://127.0.0.1:8000"
Auth = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]


@app.get("/genie/mode")
async def mode():
    return {"mode": "Groq" if settings.groq_api_key else "Local demo"}


@app.post("/genie/chat")
async def chat(turn: Turn, auth: Auth):
    token = auth.credentials
    async with httpx.AsyncClient(
        trust_env=False, headers={"Authorization": "Bearer " + token}
    ) as api:
        response = await api.get(Commerce + "/api/me")
        if response.is_success:
            cart = (await api.get(Commerce + "/api/cart")).raise_for_status().json()
    if not response.is_success:
        raise HTTPException(response.status_code, "Session unavailable")
    profile = {
        k: v
        for k, v in response.json().items()
        if k in {"city", "diet", "allergens", "default_budget"}
    }
    for key, old in list(rooms.items()):
        if not old.lock.locked() and time.monotonic() - old.last > 1800:
            del rooms[key]
    room = rooms.setdefault(sha256(token.encode()).hexdigest(), Room())
    if room.lock.locked():
        raise HTTPException(409, "A turn is already running")
    session = room.conversation

    async def stream():
        async with room.lock:
            room.last = time.monotonic()
            session.cart = cart
            model = None
            try:
                if settings.groq_api_key:
                    model = AsyncGroq(
                        api_key=settings.groq_api_key.get_secret_value(), timeout=25, max_retries=0
                    )
                async with Client(
                    Commerce + "/mcp", auth=Bearer(token), read_timeout_seconds=15
                ) as client:
                    tools = (await client.list_tools()).tools
                    graph = build_agent(
                        client,
                        session,
                        turn.text,
                        turn.challenge,
                        model,
                        settings.groq_model,
                        tools,
                        profile,
                    )
                    summary = []
                    async for event in graph.astream(
                        {"steps": 0, "action": "", "args": {}}, stream_mode="custom"
                    ):
                        if event["type"] == "text":
                            summary.append(event["text"])
                        if event["type"] == "results":
                            summary.append(
                                json.dumps([[r["id"], r["name"]] for r in event["rows"][:25]])
                            )
                        yield json.dumps(event) + "\n"
                    session.history = (
                        session.history
                        + [
                            {"role": "user", "content": turn.text},
                            {"role": "assistant", "content": "".join(summary)[:1600]},
                        ]
                    )[-8:]
            except Exception:
                session.pending = None
                yield (
                    json.dumps(
                        {
                            "type": "error",
                            "text": (
                                "Connection interrupted. Check cart and order history "
                                "before retrying. If using Groq, check the API key and model."
                            ),
                        }
                    )
                    + "\n"
                )
            finally:
                if model:
                    await model.close()

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
