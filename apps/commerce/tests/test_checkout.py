from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from twiggy_commerce.models import CheckoutReview, Dish, Order, OrderItem, Restaurant, User

ITEMS = "/api/cart/items"
ORDERS = "/api/orders"
PREVIEW = ORDERS + "/preview"
CONFIRM = {"expected_total": 343, "confirmed": True}


async def add(client, headers, quantity=1):
    result = await client.post(
        ITEMS, headers=headers, json={"dish_id": "D0001", "quantity": quantity}
    )
    assert result.status_code == 200
    return result.json()


def conflict(response, code):
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == code


async def test_order_is_atomic_scoped_and_keeps_prices(client, db, seeded, authorize):
    owner, other = await authorize(), await authorize()
    conflict(await client.post(PREVIEW, headers=owner), "empty_cart")
    await add(client, owner)
    conflict(await client.post(ORDERS, headers=owner, json=CONFIRM), "preview_required")
    preview = (await client.post(PREVIEW, headers=owner)).json()
    assert preview["cart"]["total"] == 343
    no = CONFIRM | {"confirmed": False}
    conflict(await client.post(ORDERS, headers=owner, json=no), "confirmation_required")
    for value in ["true", 1, None]:
        bad = await client.post(ORDERS, headers=owner, json=CONFIRM | {"confirmed": value})
        assert bad.status_code == 422
    order = await client.post(ORDERS, headers=owner, json=CONFIRM)
    assert order.status_code == 201, order.text
    data = order.json()
    assert (
        data["status"] == "PLACED"
        and data["eta_minutes"] == preview["cart"]["delivery"]["eta_minutes"]
    )
    assert data["items"] == [{"dish_id": "D0001", "quantity": 1, "unit_price": 343}]
    assert (await client.get("/api/cart", headers=owner)).json()["items"] == []
    assert await db.scalar(select(func.count()).select_from(CheckoutReview)) == 0
    conflict(await client.post(ORDERS, headers=owner, json=CONFIRM), "empty_cart")
    path = ORDERS + "/" + data["id"]
    await db.execute(update(Dish).where(Dish.id == "D0001").values(price=100))
    assert (await client.get(path, headers=owner)).json() == data
    assert (await client.get(path, headers=other)).status_code == 404
    assert (await client.post(path + "/cancel", headers=other)).status_code == 404
    assert (await client.get(ORDERS, headers=other)).json() == []
    cancelled = await client.post(path + "/cancel", headers=owner)
    assert cancelled.json()["status"] == "CANCELLED"


async def test_high_total_requires_separate_decision(client, seeded, authorize, db):
    headers = await authorize()
    await add(client, headers, 6)
    preview = (await client.post(PREVIEW, headers=headers)).json()
    assert preview["cart"]["requires_reconfirmation"] is True
    first = {"expected_total": 2058, "confirmed": True}
    second = first | {"reconfirmed": True}
    conflict(await client.post(ORDERS, headers=headers, json=second), "unexpected_reconfirmation")
    for _ in range(2):
        conflict(await client.post(ORDERS, headers=headers, json=first), "reconfirmation_required")
    assert await db.scalar(select(func.count()).select_from(Order)) == 0
    assert (await client.get("/api/cart", headers=headers)).json()["total"] == 2058
    await client.post(PREVIEW, headers=headers)
    conflict(await client.post(ORDERS, headers=headers, json=second), "unexpected_reconfirmation")
    conflict(await client.post(ORDERS, headers=headers, json=first), "reconfirmation_required")
    placed = await client.post(ORDERS, headers=headers, json=second)
    assert placed.status_code == 201 and placed.json()["total"] == 2058


async def test_exactly_2000_needs_one_confirmation(client, seeded, authorize, db):
    await db.execute(update(Dish).where(Dish.id == "D0001").values(price=400))
    headers = await authorize()
    cart = await add(client, headers, 5)
    assert cart["over_budget"] and not cart["requires_reconfirmation"]
    await client.post(PREVIEW, headers=headers)
    res = await client.post(ORDERS, headers=headers, json=CONFIRM | {"expected_total": 2000})
    assert res.status_code == 201


async def test_review_expires_and_edits_invalidate_even_if_undone(client, seeded, authorize, db):
    headers = await authorize()
    await add(client, headers)
    await client.post(PREVIEW, headers=headers)
    await db.execute(
        update(CheckoutReview).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    conflict(await client.post(ORDERS, headers=headers, json=CONFIRM), "preview_required")
    await client.post(PREVIEW, headers=headers)
    await add(client, headers)
    await client.patch(ITEMS + "/D0001", headers=headers, json={"quantity": 1})
    conflict(await client.post(ORDERS, headers=headers, json=CONFIRM), "preview_required")


async def test_checkout_failure_rolls_back_cart_and_order(
    client, db, seeded, authorize, monkeypatch
):
    headers = await authorize()
    await add(client, headers)
    await client.post(PREVIEW, headers=headers)

    async def fail_after_cart_clear(db, order):
        raise RuntimeError("Simulated failure before commit")

    with monkeypatch.context() as patch:
        patch.setattr("twiggy_commerce.orders.details", fail_after_cart_clear)
        with pytest.raises(RuntimeError, match="Simulated failure"):
            await client.post(ORDERS, headers=headers, json=CONFIRM)
    for table in (Order, OrderItem):
        assert await db.scalar(select(func.count()).select_from(table)) == 0
    assert (await client.get("/api/cart", headers=headers)).json()["total"] == 343
    assert (await client.post(ORDERS, headers=headers, json=CONFIRM)).status_code == 201


async def test_reviews_are_private_and_total_must_match(client, seeded, authorize):
    owner, other = await authorize(), await authorize()
    await add(client, owner)
    await add(client, other)
    await client.post(PREVIEW, headers=owner)
    conflict(await client.post(ORDERS, headers=other, json=CONFIRM), "preview_required")
    wrong = CONFIRM | {"expected_total": 1}
    conflict(await client.post(ORDERS, headers=owner, json=wrong), "preview_required")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (
            update(Restaurant).where(Restaurant.id == "R001").values(is_open=False),
            "restaurant_closed",
        ),
        (update(Dish).where(Dish.id == "D0001").values(price=350), "preview_required"),
        (update(Dish).where(Dish.id == "D0001").values(allergens=["peanut"]), "allergen_conflict"),
        (update(User).values(diet="jain"), "diet_conflict"),
    ],
)
async def test_checkout_revalidates_after_preview(client, db, seeded, authorize, change, code):
    headers = await authorize()
    await add(client, headers)
    await client.post(PREVIEW, headers=headers)
    await db.execute(change)
    conflict(await client.post(ORDERS, headers=headers, json=CONFIRM), code)
    assert await db.scalar(select(func.count()).select_from(Order)) == 0
    assert len((await client.get("/api/cart", headers=headers)).json()["items"]) == 1
