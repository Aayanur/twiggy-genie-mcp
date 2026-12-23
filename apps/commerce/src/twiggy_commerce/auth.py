"""Password and evaluation accounts share the same bearer-token lookup."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from .db import DB
from .models import AccessToken, User
from .schemas import Credentials, EvalProfile, Profile, Signup, Token

router = APIRouter(tags=["accounts"])
eval_router = APIRouter(tags=["evaluation"])
passwords = PasswordHash.recommended()
dummy_hash = passwords.hash(secrets.token_urlsafe(32))
bearer = HTTPBearer(auto_error=False)


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def issue_token(
    db: AsyncSession, user_id: UUID, request: Request, response: Response
) -> Token:
    value = secrets.token_urlsafe(32)
    ttl = timedelta(minutes=request.app.state.settings.token_ttl_minutes)
    db.add(AccessToken(digest=digest(value), user_id=user_id, expires_at=datetime.now(UTC) + ttl))
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return Token(token=value)


async def resolve_token(db: AsyncSession, token: str) -> User | None:
    return await db.scalar(
        select(User)
        .join(AccessToken)
        .where(AccessToken.digest == digest(token), AccessToken.expires_at > func.now())
    )


async def current_user(
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    user = await resolve_token(db, credentials.credentials) if credentials else None
    if user is None:
        raise HTTPException(401, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[User, Depends(current_user)]


@router.post("/auth/signup", status_code=201)
async def signup(data: Signup, db: DB, request: Request, response: Response) -> Token:
    password_hash = await run_in_threadpool(passwords.hash, data.password.get_secret_value())
    statement = (
        insert(User)
        .values(
            **data.model_dump(exclude={"email", "password"}),
            email=data.email.lower(),
            password_hash=password_hash,
        )
        .on_conflict_do_nothing(index_elements=["email"])
        .returning(User.id)
    )
    user_id = await db.scalar(statement)
    if user_id is None:
        raise HTTPException(409, "Email is already registered")
    return await issue_token(db, user_id, request, response)


@router.post("/auth/login")
async def login(data: Credentials, db: DB, request: Request, response: Response) -> Token:
    user = await db.scalar(select(User).where(User.email == data.email.lower()))
    valid = await run_in_threadpool(
        passwords.verify,
        data.password.get_secret_value(),
        user.password_hash if user else dummy_hash,
    )
    if user is None or not valid:
        raise HTTPException(401, "Invalid email or password")
    return await issue_token(db, user.id, request, response)


@eval_router.post("/eval/token")
async def eval_token(data: EvalProfile, db: DB, request: Request, response: Response) -> Token:
    """Create a distinct account even if two evaluation profiles are identical."""
    user = User(
        city=data.city,
        address=data.city,
        lat=data.lat,
        lng=data.lng,
        diet=data.diet,
        allergens=data.allergens,
        default_budget=data.budget,
    )
    db.add(user)
    await db.flush()
    return await issue_token(db, user.id, request, response)


@router.get("/me")
async def get_profile(user: CurrentUser) -> Profile:
    return Profile.model_validate(user)
