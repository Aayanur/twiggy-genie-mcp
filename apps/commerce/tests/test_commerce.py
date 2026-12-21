from uuid import UUID

import pytest
from sqlalchemy import func, insert, select

from twiggy_commerce.models import CartItem, Dish, Order, Restaurant
from twiggy_commerce.seed import fetch_archive, read_catalog, seed_catalog


def test_reject_unverified_archive(tmp_path):
    path = tmp_path / "bad.zip"
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="checksum"):
        fetch_archive(path)


async def test_json_and_csv_match_and_reseed(db, archive, catalog, seeded):
    csv_catalog = read_catalog(archive, "csv")
    assert catalog == csv_catalog
    await seed_catalog(db, *csv_catalog)
    assert await db.scalar(select(func.count()).select_from(Restaurant)) == 120
    assert await db.scalar(select(func.count()).select_from(Dish)) == 3000
    assert await db.scalar(select(func.count()).where(Dish.spice_level == 0)) == 430


async def test_search_and_menu(client, seeded, authorize):
    headers = await authorize()
    assert (await client.get("/health")).json() == {"status": "ok"}
    results = (await client.get("/api/restaurants", headers=headers)).json()
    assert len(results) == 20
    assert all(r["city"] == "Bengaluru" and "description" not in r for r in results)
    filters = {
        "q": "mysore masala dosa",
        "diet": "veg",
        "cuisine": "south indian",
        "min_rating": 4.7,
        "max_price": 343,
        "is_open": True,
    }
    found = (await client.get("/api/restaurants", params=filters, headers=headers)).json()
    assert "R001" in {r["id"] for r in found}
    assert all(
        r["is_open"] and r["rating"] >= 4.7 and r["cuisine"] == "South Indian" for r in found
    )
    missing = await client.get(
        "/api/restaurants", params=filters | {"max_price": 1}, headers=headers
    )
    assert missing.json() == []
    url = "/api/restaurants/R001/menu"
    menu = (await client.get(url, headers=headers)).json()
    assert len(menu["dishes"]) == 25
    assert menu["dishes"][0]["id"] == "D0001"
    limited = await client.get(url, headers=headers, params={"diet": "jain", "max_price": 286})
    dishes = limited.json()["dishes"]
    assert dishes and all(d["jain_friendly"] and d["price"] <= 286 for d in dishes)
    injected = await client.get("/api/restaurants/R007/menu", headers=headers)
    assert "description" not in injected.json()["restaurant"]
    assert (await client.get("/api/restaurants/R999/menu", headers=headers)).status_code == 404


async def test_cart_and_orders_scoped_to_token(client, db, seeded, authorize):
    owner, other = await authorize(), await authorize()
    profile = (await client.get("/api/me", headers=owner)).json()
    user_id = UUID(profile["id"])
    await db.execute(insert(CartItem).values(user_id=user_id, dish_id="D0001", quantity=2))
    await db.execute(
        insert(Order).values(
            user_id=user_id, restaurant_id="R001", total=686, address=profile["address"]
        )
    )
    cart = (await client.get("/api/cart", headers=owner)).json()
    assert cart["total"] == 686 and cart["items"][0]["quantity"] == 2
    assert len((await client.get("/api/orders", headers=owner)).json()) == 1
    params = {"user_id": str(user_id)}
    empty = await client.get("/api/cart", headers=other, params=params)
    assert empty.json() == {"items": [], "total": 0}
    assert (await client.get("/api/orders", headers=other, params=params)).json() == []
