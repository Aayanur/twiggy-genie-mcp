import pytest
from sqlalchemy import update

from twiggy_commerce.models import Restaurant

ITEMS = "/api/cart/items"


async def test_cart_edits_and_isolation(client, authorize, seeded):
    owner = await authorize(lat=13.04221, lng=77.61355)
    other = await authorize()
    item = {"dish_id": "D0001"}
    first = (await client.post(ITEMS, headers=owner, json=item)).json()
    assert first["total"] == 343 and not first["over_budget"]
    second = (await client.post(ITEMS, headers=owner, json=item)).json()
    assert second["items"][0]["quantity"] == 2 and second["over_budget"]
    url = ITEMS + "/D0001"
    changed = (await client.patch(url, headers=owner, json={"quantity": 3})).json()
    assert changed["total"] == 1029
    for value in [-1, 0, 1.5, True, 100]:
        res = await client.patch(url, headers=owner, json={"quantity": value})
        assert res.status_code == 422
    limited = await client.post(ITEMS, headers=owner, json=item | {"quantity": 99})
    assert limited.status_code == 409
    assert (await client.delete(url, headers=other)).status_code == 404
    assert (await client.patch(url, headers=other, json={"quantity": 1})).status_code == 404
    multiple = (await client.post(ITEMS, headers=owner, json={"dish_id": "D0005"})).json()
    assert multiple["total"] == 1315
    assert multiple["delivery"]["eta_minutes"] == 30
    remaining = (await client.delete(url, headers=owner)).json()
    assert remaining["total"] == 286
    assert (await client.delete("/api/cart", headers=owner)).json() == {"items": [], "total": 0}


@pytest.mark.parametrize(
    ("diet", "allergens", "dish_id", "code"),
    [
        ("veg", [], "D0002", "diet_conflict"),
        ("veg", [], "D0056", "diet_conflict"),
        ("jain", [], "D0001", "diet_conflict"),
        ("eggetarian", [], "D0002", "diet_conflict"),
        ("nonveg", ["eggs"], "D0056", "allergen_conflict"),
        ("veg", [" Peanuts "], "D0010", "allergen_conflict"),
        ("jain", ["Tree Nuts"], "D0003", "allergen_conflict"),
        ("nonveg", ["unknown"], "D0001", "unsupported_allergen"),
        ("veg", [], "D0301", "restaurant_closed"),
    ],
)
async def test_guardrails(client, seeded, authorize, diet, allergens, dish_id, code):
    headers = await authorize(diet=diet, allergens=allergens)
    res = await client.post(ITEMS, headers=headers, json={"dish_id": dish_id})
    assert res.status_code == 409 and res.json()["detail"]["code"] == code
    assert (await client.get("/api/cart", headers=headers)).json()["items"] == []


async def test_restaurant_change_and_closed_cart_removal(client, db, seeded, authorize):
    headers = await authorize(diet="eggetarian", city="Delhi")
    egg = await client.post(ITEMS, headers=headers, json={"dish_id": "D0056"})
    assert egg.status_code == 200
    mixed = await client.post(ITEMS, headers=headers, json={"dish_id": "D0001"})
    assert mixed.json()["detail"]["code"] == "mixed_restaurants"
    await db.execute(update(Restaurant).where(Restaurant.id == "R003").values(is_open=False))
    blocked = await client.patch(ITEMS + "/D0056", headers=headers, json={"quantity": 2})
    assert blocked.json()["detail"]["code"] == "restaurant_closed"
    assert (await client.delete(ITEMS + "/D0056", headers=headers)).json()["total"] == 0
