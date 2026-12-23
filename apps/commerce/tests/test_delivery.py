from twiggy_commerce.delivery import Destination, travel_time
from twiggy_commerce.models import Restaurant


def test_haversine_distance():
    start = Restaurant(lat=0, lng=0)
    assert travel_time(start, Destination(0, 0, "coordinates")) == 0
    # 0.1 degree on the equator is ~11.12 km. At 25 km/h this rounds up to 27 minutes.
    assert travel_time(start, Destination(0, 0.1, "coordinates")) == 27


async def test_eta_uses_delivery_coordinates_and_matching_dish(client, authorize, seeded):
    headers = await authorize(lat=13.04221, lng=77.61355)
    path = "/api/restaurants"
    menu = (await client.get(f"{path}/R001/menu?max_eta_minutes=10", headers=headers)).json()
    assert menu["restaurant"]["eta_basis"] == "coordinates"
    assert menu["restaurant"]["travel_minutes"] == 0
    assert menu["dishes"][0]["id"] == "D0001"
    assert all(d["eta_minutes"] == d["prep_minutes"] == 10 for d in menu["dishes"])

    # R001 has ten-minute dishes, but the cheapest Jain Rava Upma takes 18 minutes.
    params = {"q": "Rava Upma", "diet": "jain", "max_price": 228, "max_eta_minutes": 17}
    data = (await client.get(path, params=params, headers=headers)).json()
    assert "R001" not in {r["id"] for r in data}
    params["max_eta_minutes"] = 18
    data = (await client.get(path, params=params, headers=headers)).json()
    assert next(r for r in data if r["id"] == "R001")["eta_minutes"] == 18


async def test_city_fallback_and_missing_destination(client, authorize, seeded):
    path = "/api/restaurants/R001/menu"
    menu = (await client.get(path, headers=await authorize())).json()
    r = menu["restaurant"]
    assert r["eta_basis"] == "city_estimate" and r["travel_minutes"] > 0
    assert menu["dishes"][0]["eta_minutes"] == 10 + r["travel_minutes"]
    unknown = await authorize(city="Unknown")
    data = (await client.get(path, headers=unknown)).json()
    assert data["restaurant"]["eta_basis"] == "unavailable"
    assert data["dishes"][0]["eta_minutes"] is None
    invalid = await client.post("/api/eval/token", json={"city": "Delhi", "diet": "veg", "lat": 0})
    assert invalid.status_code == 422
