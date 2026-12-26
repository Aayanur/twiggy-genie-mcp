"""Advance due orders with one async worker per running API process."""

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .models import Order, OrderStatus

log = logging.getLogger(__name__)

NEXT: dict[OrderStatus, OrderStatus] = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}


async def advance_due_orders(db: AsyncSession, step: timedelta) -> int:
    """Advance each due order once. A concurrent worker or cancellation can own the row."""
    due = await db.scalars(
        select(Order)
        .where(
            Order.next_transition_at <= func.statement_timestamp(),
            Order.status.in_(NEXT.keys()),
        )
        .order_by(Order.next_transition_at, Order.id)
        .limit(100)
        .with_for_update(skip_locked=True)
    )
    count = 0
    for order in due:
        order.status = NEXT[order.status]
        # Resume the original schedule after downtime, one stage per poll.
        if order.status in NEXT:
            order.next_transition_at += step
        else:
            order.next_transition_at = None
        count += 1
    return count


async def simulate_orders(
    sessions: async_sessionmaker[AsyncSession],
    step_seconds: float,
    stop: asyncio.Event,
    wake: asyncio.Event,
) -> None:
    step = timedelta(seconds=step_seconds)
    while not stop.is_set():
        # Clear before querying so a checkout committed during the query cannot be lost.
        wake.clear()
        delay = min(step_seconds, 1.0)
        try:
            async with sessions.begin() as db:
                await advance_due_orders(db, step)
                pending = await db.scalar(select(func.min(Order.next_transition_at)))
                if pending is None:
                    delay = None
        except SQLAlchemyError:
            log.exception("Order simulation tick failed. Retrying on the next poll.")
        try:
            await asyncio.wait_for(wake.wait(), timeout=delay)
        except TimeoutError:
            pass
