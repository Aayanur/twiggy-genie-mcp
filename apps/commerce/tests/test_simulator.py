from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_commerce.models import Order
from twiggy_commerce.simulator import advance_due_orders


@pytest.fixture
async def placed(client, authorize, seeded):
    client.headers.update(await authorize())
    await client.post("/api/cart/items", json={"dish_id": "D0001"})
    preview = (await client.post("/api/orders/preview")).json()
    res = await client.post(
        "/api/orders",
        json={
            "confirmation_id": preview["confirmation_id"],
            "confirmed": True,
            "expected_total": 343,
        },
    )
    assert res.status_code == 201
    assert res.json()["status"] == "PLACED"
    return UUID(res.json()["id"])


async def tick(db, order_id, *, due=True):
    # Advance the persisted deadline instead of sleeping through the demo.
    if due:
        await db.execute(
            update(Order)
            .where(Order.id == order_id)
            .values(next_transition_at=func.statement_timestamp())
        )
    async with AsyncSession(db, join_transaction_mode="create_savepoint") as session:
        async with session.begin():
            return await advance_due_orders(session, timedelta(hours=1))


async def test_lifecycle_and_terminal_delivery(client, db, placed):
    path = f"/api/orders/{placed}"
    assert await tick(db, placed, due=False) == 0
    for status in ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]:
        assert await tick(db, placed) == 1
        assert (await client.get(path)).json()["status"] == status
        if status != "ACCEPTED":
            res = await client.post(path + "/cancel")
            assert res.status_code == 409
    assert await db.scalar(select(Order.next_transition_at).where(Order.id == placed)) is None
    assert await tick(db, placed, due=False) == 0


async def test_cancel_accepted_stops_future_ticks(client, db, placed):
    path = f"/api/orders/{placed}"
    assert await tick(db, placed) == 1
    assert (await client.post(path + "/cancel")).json()["status"] == "CANCELLED"
    assert await db.scalar(select(Order.next_transition_at).where(Order.id == placed)) is None
    assert await tick(db, placed, due=False) == 0
    assert (await client.get(path)).json()["status"] == "CANCELLED"
