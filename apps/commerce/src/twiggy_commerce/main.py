import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from . import auth, cart, commerce, orders
from .db import DB, Settings, make_engine
from .simulator import simulate_orders


def create_app(settings: Settings | None = None, *, engine_factory=None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = (engine_factory or make_engine)(settings)
        app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
        stop = asyncio.Event()
        try:
            async with asyncio.TaskGroup() as workers:
                workers.create_task(
                    simulate_orders(
                        app.state.sessions, settings.order_step_seconds, stop, app.state.order_wake
                    )
                )
                try:
                    yield
                finally:
                    stop.set()
                    app.state.order_wake.set()
        finally:
            await engine.dispose()

    app = FastAPI(title="Twiggy Commerce API", version="0.3.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.order_wake = asyncio.Event()
    app.include_router(auth.router, prefix="/api")
    if settings.enable_eval_token:
        app.include_router(auth.eval_router, prefix="/api")
    app.include_router(commerce.router, prefix="/api")
    app.include_router(cart.router, prefix="/api")
    app.include_router(orders.router, prefix="/api")

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        # FastAPI's default error details may echo a submitted password.
        errors = [{key: err[key] for key in ("loc", "msg", "type")} for err in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": errors})

    @app.get("/health")
    async def health(db: DB) -> dict[str, str]:
        await db.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app
